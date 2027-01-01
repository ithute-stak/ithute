from types import SimpleNamespace
from uuid import UUID
from fastapi import Depends, HTTPException, Response, Query
from ithute_shared import ProductSession
from pydantic import BaseModel, ConfigDict, Field, UUID4
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from . import storage as m
from .inventory import InventoryRegistration
from .servers import (
    InfrastructureServerCreate,
    InfrastructureServerUpdate,
    InfrastructureAgentCommandCreate,
    _hostname,
    registration,
    apply_update,
    _validated_agent_command,
)
from .service import include_incidents, server, summary, latest, report, refresh, audit


class IncidentReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: UUID
    server_id: UUID
    incident_id: UUID
    hostname: str = Field(min_length=3, max_length=253)
    code: str
    severity: str
    message: str
    revision: int = Field(strict=True, ge=1)


def open_reviews(scope, hostname, incident_id=None):
    db, tenant, _ = scope
    # Read each displayed alert and its transition count together. An
    # escalation can reopen the same incident after a previous acknowledgement.
    revision = (
        select(func.count(m.Audit.id))
        .where(
            m.Audit.server_id == m.Incident.server_id,
            m.Audit.reference == m.Incident.id,
            m.Audit.action.in_(("incident.open", "incident.acknowledge", "incident.escalate")),
        )
        .correlate(m.Incident)
        .scalar_subquery()
    )
    query = (
        select(m.Server, m.Incident, revision)
        .join(m.Incident, m.Incident.server_id == m.Server.id)
        .where(
            m.Server.tenant_id == tenant, m.Server.hostname == hostname,
            m.Incident.status == "open", m.Incident.resolved_at.is_(None),
        )
        .order_by(m.Incident.opened_at.desc(), m.Incident.id)
    )
    if incident_id is not None:
        query = query.where(m.Incident.id == incident_id)
    for row, alert, version in db.execute(query):
        if version < 1:
            raise HTTPException(409, "Incident history requires review")
        yield row, alert, IncidentReview(
            tenant_id=tenant, server_id=row.id, incident_id=alert.id,
            hostname=row.hostname, code=alert.code, severity=alert.severity,
            message=alert.message, revision=version,
        )


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    cpu_alert_percent: int = Field(ge=50, le=100)
    memory_alert_percent: int = Field(ge=50, le=100)
    disk_alert_percent: int = Field(ge=50, le=100)
    offline_alert_minutes: int = Field(ge=2, le=1440)


class ThresholdChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    server_id: UUID
    hostname: str = Field(min_length=3, max_length=253)
    revision: int = Field(strict=True, ge=0)
    previous: Limits
    limits: Limits


def threshold_snapshot(scope, hostname):
    db, tenant, _ = scope
    # Include legacy PATCH events. A change followed by a reversal still
    # invalidates a review. Read both versions and values in one statement.
    revision = (
        select(func.count(m.Audit.id))
        .where(m.Audit.server_id == m.Server.id,
               m.Audit.action.in_(("server.update", "thresholds.update")))
        .scalar_subquery()
    )
    found = db.execute(
        select(m.Server, revision).where(
            m.Server.tenant_id == tenant, m.Server.hostname == hostname
        )
    ).one_or_none()
    if found is None:
        raise HTTPException(404, "Unknown server")
    row, version = found
    return row, dict(
        server_id=row.id, hostname=row.hostname, tenant_id=tenant,
        revision=version, limits=Limits.model_validate(row, from_attributes=True),
    )


def install(app, access, service):
    prefix = "/api/v1/operations/tenants/{tenant_id}"
    item = prefix + "/servers/{server_id}"

    def scoped(permission, *, lock=None):
        def session(
            response: Response,
            grant: ProductSession = Depends(access.require(permission)),
        ):
            response.headers["Cache-Control"] = "private, no-store"
            try:
                tenant = UUID(grant.tenant)
                actor = SimpleNamespace(id=UUID(grant.subject))
            except ValueError:
                raise HTTPException(403, "Invalid identity") from None
            with service.sessions() as db:
                stmt = select(m.Account).where(m.Account.tenant_id == tenant)
                if (permission != "operations.read" if lock is None else lock):
                    stmt = stmt.with_for_update()
                if db.scalar(stmt) is None:
                    raise HTTPException(403, "Operations account required")
                yield db, tenant, actor

        return Depends(session)

    read = scoped("operations.read")
    manage = scoped("operations.manage")

    @app.get(prefix + "/incident-review")
    def review_incidents(hostname: str = Query(min_length=3, max_length=253), scope=read):
        name = _hostname(hostname)
        db, tenant, _ = scope
        known = db.scalar(select(m.Server.id).where(
            m.Server.hostname == name, m.Server.tenant_id == tenant
        ))
        if known is None:
            raise HTTPException(404, "Unknown server")
        return [entry for _, _, entry in open_reviews(scope, name)]

    @app.post(prefix + "/incident-review")
    def confirm_incident(payload: IncidentReview, scope=manage):
        # The same account lock serializes refresh, legacy acknowledgements
        # and reviewed writes. A replay must reload instead of adding an audit.
        db, tenant, actor = scope
        if payload.tenant_id != tenant:
            raise HTTPException(403, "Wrong tenant")
        match = next(open_reviews(scope, payload.hostname, payload.incident_id), None)
        if not match or match[2] != payload:
            raise HTTPException(409, "Reload the incident before acknowledging")
        row, alert, reviewed = match
        alert.status = "acknowledged"
        event = m.Audit(
            server_id=row.id, action="incident.acknowledge",
            actor=actor.id, reference=alert.id,
        )
        try:
            db.add(event)
            db.flush()
            receipt = dict(**reviewed.model_dump(), status=alert.status, audit_id=event.id)
            db.commit()
        except SQLAlchemyError:
            db.rollback()
            raise HTTPException(503, "Acknowledgement unconfirmed. Reload incidents") from None
        return receipt

    @app.get(prefix + "/thresholds")
    def thresholds(hostname: str = Query(min_length=3, max_length=253), scope=read):
        return threshold_snapshot(scope, _hostname(hostname))[1]

    @app.post(prefix + "/thresholds")
    def change_thresholds(payload: ThresholdChange, scope=manage):
        # All management paths hold the tenant account lock until commit.
        row, current = threshold_snapshot(scope, payload.hostname)
        if (payload.server_id != row.id or payload.revision != current["revision"]
                or payload.previous != current["limits"]):
            raise HTTPException(409, "Reload this server before editing")
        if payload.previous == payload.limits:
            raise HTTPException(422, "Thresholds unchanged")
        apply_update(row, InfrastructureServerUpdate(**payload.limits.model_dump()))
        audit(scope, row, "thresholds.update", row.id)
        scope[0].flush()
        result = threshold_snapshot(scope, payload.hostname)[1]
        scope[0].commit()
        return result

    inventory_path = prefix + "/inventory-registration"

    def inventory_error(status, detail):
        return HTTPException(status, detail, headers={"Cache-Control": "private, no-store"})

    def inventory_receipt(row, event, payload):
        return dict(**payload.model_dump(), tenant_id=row.tenant_id,
                    server_id=row.id, status=row.status, audit_id=event.id)

    @app.post(inventory_path)
    def register_inventory(payload: InventoryRegistration, scope=manage):
        db, tenant, actor = scope
        # Existing tenant lock serializes same-tenant hostnames. The existing
        # primary key is the cross-tenant unique request reference. Never
        # disclose whether a conflicting reference belongs to another tenant.
        row = m.Server(id=payload.request_id, tenant_id=tenant, status="disabled",
                       **registration(InfrastructureServerCreate(
                           name=payload.name, hostname=payload.hostname,
                           region=payload.region, roles=[payload.role])))
        try:
            db.add(row)
            db.flush()
        except IntegrityError:
            db.rollback()
            raise inventory_error(409, "Registration conflicts with existing inventory") from None
        except SQLAlchemyError:
            db.rollback()
            raise inventory_error(503, "Registration unconfirmed. Check the stored reference") from None
        try:
            event = m.Audit(server_id=row.id, actor=actor.id,
                            action="server.register.reviewed", reference=row.id)
            db.add(event)
            db.flush()
            receipt = inventory_receipt(row, event, payload)
            db.commit()
        except SQLAlchemyError:
            db.rollback()
            raise inventory_error(503, "Registration unconfirmed. Check the stored reference") from None
        return receipt

    @app.get(inventory_path)
    def recover_inventory(request_id: UUID4, scope=scoped("operations.manage", lock=False)):
        db, tenant, actor = scope
        # Attest only the original disabled metadata, not a potentially
        # different current record. One SQL snapshot includes the actor-bound
        # registration and the entire history of metadata changes (including
        # legacy PATCH and change/revert).
        history = select(func.count(m.Audit.id)).where(
            m.Audit.server_id == m.Server.id,
            m.Audit.action.in_(("server.register", "server.register.reviewed",
                                "server.update", "thresholds.update")),
        ).correlate(m.Server).scalar_subquery()
        try:
            found = db.execute(select(m.Server, m.Audit, history).join(
                m.Audit, m.Audit.server_id == m.Server.id,
            ).where(
                m.Server.tenant_id == tenant, m.Server.id == request_id,
                m.Audit.action == "server.register.reviewed",
                m.Audit.actor == actor.id, m.Audit.reference == request_id,
            )).all()
        except SQLAlchemyError:
            db.rollback()
            raise inventory_error(503, "Stored registration unavailable") from None
        if not found:
            raise inventory_error(404, "Unknown registration reference")
        if len(found) != 1:
            raise inventory_error(409, "Registration history requires review")
        row, event, count = found[0]
        try:
            roles = summary(row)["roles"]
            if (count != 1 or row.status != "disabled" or len(roles) != 1
                    or any(value is not None for value in (row.public_ip, row.provider, row.notes))):
                raise ValueError("Registration changed")
            payload = InventoryRegistration(request_id=row.id, name=row.name,
                                            hostname=row.hostname, region=row.region,
                                            role=roles[0])
            # Require exact persisted canonical fields, including role JSON;
            # do not clean up a corrupted or modified row on read.
            canonical = registration(InfrastructureServerCreate(
                name=payload.name, hostname=payload.hostname, region=payload.region,
                roles=[payload.role]))
            if any(getattr(row, key) != value for key, value in canonical.items()):
                raise ValueError("Registration changed")
        except (ValueError, TypeError):
            raise inventory_error(409, "Registration history requires review") from None
        return inventory_receipt(row, event, payload)

    @app.post(prefix + "/servers", status_code=201)
    def create(payload: InfrastructureServerCreate, scope=manage):
        db, tenant, _ = scope
        row = m.Server(tenant_id=tenant, **registration(payload))
        db.add(row)
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(409, "Server already registered") from exc
        audit(scope, row, "server.register", row.id)
        result = summary(row)
        db.commit()
        return result

    @app.patch(item)
    def update(server_id: UUID, payload: InfrastructureServerUpdate, scope=manage):
        row = server(scope, server_id)
        for name, value in payload.model_dump(exclude_unset=True).items():
            if value is None and name not in {"public_ip", "provider", "notes"}:
                raise HTTPException(422, "Required server field")
        apply_update(row, payload)
        audit(scope, row, "server.update", row.id)
        result = summary(row)
        scope[0].commit()
        return result

    @app.get(prefix + "/servers")
    def listing(scope=read):
        db, tenant, _ = scope
        return [
            summary(r)
            for r in db.scalars(
                select(m.Server)
                .where(m.Server.tenant_id == tenant)
                .order_by(m.Server.hostname)
            )
        ]

    @app.get(item)
    def detail(server_id: UUID, scope=read):
        row = server(scope, server_id)
        return include_incidents(
            scope[0], row, report(row, latest(scope[0], row), service.policy)
        )

    @app.post(item + "/refresh")
    def collect(server_id: UUID, scope=scoped("operations.collect")):
        return refresh(service, scope, server(scope, server_id))

    @app.get(item + "/history")
    def history(server_id: UUID, limit: int = Query(50, ge=1, le=500), scope=read):
        row = server(scope, server_id)
        return [
            r.evidence
            for r in scope[0].scalars(
                select(m.Sample)
                .where(m.Sample.server_id == row.id)
                .order_by(m.Sample.observed_at.desc())
                .limit(limit)
            )
        ]

    @app.get(item + "/incidents")
    def incidents(server_id: UUID, scope=read):
        row = server(scope, server_id)
        return list(
            scope[0].scalars(
                select(m.Incident)
                .where(m.Incident.server_id == row.id)
                .order_by(m.Incident.opened_at.desc())
            )
        )

    @app.get(item + "/incidents/{incident_id}/status")
    def incident_status(server_id: UUID, incident_id: UUID, scope=read):
        # One statement keeps the state and transition counts on the same
        # snapshot during refresh. Never infer which operator won a race.
        db, tenant, _ = scope
        actions = ("incident.open", "incident.acknowledge", "incident.escalate", "incident.resolve")
        counts = [
            func.count(m.Audit.id).filter(m.Audit.action == action)
            for action in actions
        ]
        found = db.execute(
            select(m.Server.hostname, m.Incident.code, m.Incident.status,
                   m.Incident.resolved_at, *counts)
            .join_from(m.Server, m.Incident, m.Incident.server_id == m.Server.id)
            .outerjoin(m.Audit, (m.Audit.server_id == m.Server.id)
                       & (m.Audit.reference == m.Incident.id))
            .where(m.Server.tenant_id == tenant, m.Server.id == server_id,
                   m.Incident.id == incident_id)
            .group_by(m.Server.hostname, m.Incident.code, m.Incident.status,
                      m.Incident.resolved_at)
        ).one_or_none()
        if found is None:
            raise HTTPException(404, "Unknown incident")
        host, code, state, closed_at, opened, acknowledged, escalated, resolved = found
        # Escalation can reopen an acknowledged incident, never the reverse.
        if (
            state not in {"open", "acknowledged", "resolved"}
            or opened != 1
            or resolved != int(state == "resolved")
            or (closed_at is not None) != (state == "resolved")
            or acknowledged > opened + escalated
            or (state == "acknowledged" and not acknowledged)
            or (state == "open" and acknowledged > escalated)
        ):
            raise HTTPException(409, "Incident history requires review")
        return dict(
            tenant_id=tenant, server_id=server_id, incident_id=incident_id,
            hostname=host, code=code, status=state,
            revision=opened + acknowledged + escalated + resolved,
        )

    @app.post(item + "/incidents/{incident_id}/acknowledge")
    def acknowledge(server_id: UUID, incident_id: UUID, scope=manage):
        db = scope[0]
        row = server(scope, server_id)
        incident = db.scalar(
            select(m.Incident).where(
                m.Incident.server_id == row.id, m.Incident.id == incident_id
            )
        )
        if not incident:
            raise HTTPException(404, "Unknown incident")
        if incident.status == "resolved":
            raise HTTPException(409, "Already resolved")
        if incident.status == "open":
            incident.status = "acknowledged"
            audit(scope, row, "incident.acknowledge", incident.id)
            db.commit()
        return {"status": "acknowledged"}

    @app.put(item + "/reviews/{request_id}", status_code=202)
    def review(
        server_id: UUID,
        request_id: UUID,
        payload: InfrastructureAgentCommandCreate,
        scope=scoped("operations.review"),
    ):
        db, _, actor = scope
        row = server(scope, server_id)
        kind, clean = _validated_agent_command(payload.kind, payload.payload)
        existing = db.get(m.Review, (row.id, request_id))
        if existing and (existing.kind, existing.payload) != (kind, clean):
            raise HTTPException(409, "Request identifier already used")
        if not existing:
            db.add(
                m.Review(
                    server_id=row.id,
                    request_id=request_id,
                    actor=actor.id,
                    kind=kind,
                    payload=clean,
                )
            )
            audit(scope, row, "review.request", request_id)
            db.commit()
        return dict(status="pending", executed=False)

    @app.get(item + "/reviews")
    def reviews(server_id: UUID, scope=read):
        row = server(scope, server_id)
        return list(
            scope[0].scalars(select(m.Review).where(m.Review.server_id == row.id))
        )
