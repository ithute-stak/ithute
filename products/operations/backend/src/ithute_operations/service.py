"""Operations accepts scoped measurements, never connection strings or remote commands."""

from dataclasses import dataclass
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Callable, Annotated, Literal
from uuid import UUID
import json
from fastapi import HTTPException
from pydantic import BaseModel, AwareDatetime, Field, ConfigDict, model_validator
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from .storage import Server, Incident, Sample, Audit
from .servers import _current_alerts, _telemetry_values, _json_roles
from .backups import evaluate_backup
from .reports import service_level

Percent = Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]


class Policy(BaseModel):
    model_config = ConfigDict(frozen=True)
    backup_max_age_seconds: int = Field(gt=0)
    backup_offsite_max_age_seconds: int = Field(gt=0)
    backup_require_offsite: bool
    operations_slo_target: float = Field(gt=0, le=1)


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    tenant_id: UUID
    server_id: UUID
    observed_at: AwareDatetime
    cpu: Percent
    memory: Percent
    disks: list[Percent] = Field(min_length=1, max_length=256)
    docker_installed: bool
    docker_reachable: bool
    backup_finished: AwareDatetime | None
    backup_success: bool
    repository_healthy: bool
    offsite_checked: AwareDatetime | None = None
    offsite_healthy: bool = False
    availability_7d: float | None = Field(None, ge=0, le=1)
    applications: dict[
        Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")],
        Literal["ok", "degraded", "down", "unknown"],
    ] = Field(max_length=256)

    @model_validator(mode="after")
    def check_times(self):
        if any(
            t and t > self.observed_at
            for t in (self.backup_finished, self.offsite_checked)
        ):
            raise ValueError("Backup observation is in the future")
        return self


@dataclass(frozen=True)
class Operations:
    sessions: sessionmaker
    observe: Callable[[UUID, UUID], Observation | None]
    policy: Policy


def now():
    return datetime.now(timezone.utc)


def server(scope, key):
    db, tenant, _ = scope
    row = db.scalar(select(Server).where(Server.id == key, Server.tenant_id == tenant))
    if not row:
        raise HTTPException(404, "Unknown server")
    return row


def audit(scope, row, action, reference):
    db, _, actor = scope
    db.add(Audit(server_id=row.id, action=action, actor=actor.id, reference=reference))


def latest(db, row):
    return db.scalar(
        select(Sample)
        .where(Sample.server_id == row.id)
        .order_by(Sample.observed_at.desc())
        .limit(1)
    )


def summary(row):
    return dict(
        id=row.id,
        name=row.name,
        hostname=row.hostname,
        region=row.region,
        status=row.status,
        roles=_json_roles(row.roles_json),
        cpu_alert_percent=row.cpu_alert_percent,
        memory_alert_percent=row.memory_alert_percent,
        disk_alert_percent=row.disk_alert_percent,
        offline_alert_minutes=row.offline_alert_minutes,
    )


def report(row, sample, policy):
    if not sample:
        return dict(
            server=summary(row), status="unknown", alerts=_current_alerts(row, None)
        )
    data = Observation.model_validate(sample.evidence)
    if (data.tenant_id, data.server_id) != (row.tenant_id, row.id):
        raise HTTPException(409, "Observation scope mismatch")
    telemetry = dict(
        cpu=dict(used_percent=data.cpu),
        memory=dict(used_percent=data.memory),
        disks=[dict(used_percent=v) for v in data.disks],
        docker=dict(installed=data.docker_installed, reachable=data.docker_reachable),
    )
    agent = SimpleNamespace(
        last_seen_at=data.observed_at, telemetry_json=json.dumps(telemetry)
    )
    alerts = _current_alerts(row, agent)
    backup = evaluate_backup(
        dict(
            status="success" if data.backup_success else "failed",
            finished_at=data.backup_finished.isoformat()
            if data.backup_finished
            else None,
        ),
        dict(healthy=data.repository_healthy),
        dict(healthy=data.offsite_healthy, checked_at=data.offsite_checked.isoformat())
        if data.offsite_checked
        else None,
        policy,
        now(),
    )
    if not backup["healthy"]:
        alerts.append(
            dict(
                code="backup_unhealthy",
                severity="critical",
                message="; ".join(backup["reasons"]),
            )
        )
    slo = service_level(
        lambda k: (
            data.availability_7d if k == "mailbox_dns:slo_availability_7d" else None
        ),
        policy.operations_slo_target,
    )
    if slo["status"] == "breached":
        alerts.append(
            dict(
                code="slo_breached",
                severity="warning",
                message="Seven-day availability below target",
            )
        )
    for product, state in data.applications.items():
        if state != "ok":
            alerts.append(
                dict(
                    code="application." + product,
                    severity="critical" if state == "down" else "warning",
                    message=f"{product} is {state}",
                )
            )
    return dict(
        server=summary(row),
        observed_at=data.observed_at,
        metrics=_telemetry_values(telemetry),
        backup=backup,
        slo=slo,
        applications=data.applications,
        alerts=alerts,
        status="critical"
        if any(a["severity"] == "critical" for a in alerts)
        else "attention"
        if alerts
        else "healthy",
    )


def include_incidents(db, row, result):
    # Missing application or SLO observations cannot prove recovery.
    active = list(
        db.scalars(
            select(Incident).where(
                Incident.server_id == row.id, Incident.status != "resolved"
            )
        )
    )
    result["unresolved"] = [i.code for i in active]
    if any(i.severity == "critical" for i in active):
        result["status"] = "critical"
    elif active and result["status"] == "healthy":
        result["status"] = "attention"
    return result


def reconcile(scope, row, result):
    db = scope[0]
    active = {
        i.code: i
        for i in db.scalars(
            select(Incident).where(
                Incident.server_id == row.id, Incident.status != "resolved"
            )
        )
    }
    for alert in result["alerts"]:
        incident = active.pop(alert["code"], None)
        if not incident:
            incident = Incident(server_id=row.id, **alert)
            db.add(incident)
            db.flush()
            audit(scope, row, "incident.open", incident.id)
        else:
            if alert["severity"] == "critical" and incident.severity != "critical":
                incident.status = "open"
                audit(scope, row, "incident.escalate", incident.id)
            incident.severity = alert["severity"]
            incident.message = alert["message"]
    if any(a["code"] == "agent_offline" for a in result["alerts"]):
        return
    for code, incident in active.items():
        if (
            code.startswith("application.")
            and result["applications"].get(code.split(".", 1)[1]) != "ok"
        ):
            continue
        if code == "slo_breached" and result["slo"]["status"] != "meeting":
            continue
        incident.status = "resolved"
        incident.resolved_at = now()
        audit(scope, row, "incident.resolve", incident.id)


def refresh(service, scope, row):
    db, tenant, _ = scope
    try:
        data = service.observe(tenant, row.id)
    except Exception as exc:
        raise HTTPException(503, "Observation provider unavailable") from exc
    if not isinstance(data, Observation) or (data.tenant_id, data.server_id) != (
        tenant,
        row.id,
    ):
        raise HTTPException(503, "Scoped observation unavailable")
    if data.observed_at > now():
        raise HTTPException(409, "Future observation")
    prior = latest(db, row)
    evidence = data.model_dump(mode="json")
    if prior:
        previous = Observation.model_validate(prior.evidence)
        if data.observed_at < previous.observed_at or (
            data.observed_at == previous.observed_at and evidence != prior.evidence
        ):
            raise HTTPException(409, "Stale or conflicting observation")
    if not prior or previous.observed_at < data.observed_at:
        prior = Sample(
            server_id=row.id, observed_at=data.observed_at, evidence=evidence
        )
        db.add(prior)
        audit(scope, row, "sample.record", row.id)
    result = report(row, prior, service.policy)
    reconcile(scope, row, result)
    db.flush()
    include_incidents(db, row, result)
    db.commit()
    return result
