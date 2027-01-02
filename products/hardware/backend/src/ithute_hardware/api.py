from time import time
from uuid import UUID
from fastapi import Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from ithute_shared import ProductSession
from . import storage as m
from .service import open_incident
from .reviewed_registration import install_registration


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    server_id: UUID
    tag: str = Field(pattern="^[a-zA-Z0-9._-]{1,80}$")


class AssetReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: UUID
    equipment_id: UUID
    server_id: UUID
    tag: str = Field(pattern="^[A-Z0-9._-]{1,80}$")
    name: str = Field(min_length=1, max_length=255)
    revision: int = Field(strict=True, ge=1)


class Retirement(AssetReview):
    pass


class IncidentReview(AssetReview):
    incident_id: UUID
    severity: str = Field(pattern="^(high|critical)$")
    opened: int = Field(strict=True, ge=1)
    summary: str = Field(min_length=1)
    maintenance_until: int | None = Field(strict=True)


class Maintenance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    until: int | None = Field(strict=True)


class WindowReview(AssetReview):
    previous: int | None = Field(strict=True)


class WindowChange(WindowReview):
    until: int | None = Field(strict=True)


class Window(Maintenance):
    equipment_id: UUID
    server_id: UUID
    tag: str = Field(pattern="^[A-Z0-9._-]{1,80}$")
    previous: int | None = Field(strict=True)


def inventory(row):
    return dict(
        id=row.id,
        server_id=row.server_id,
        name=row.name,
        tag=row.tag,
        retired=row.retired,
        maintenance_until=row.maintenance_until,
        last_seen=row.last_seen,
    )


def report(sample):
    return dict(
        id=sample.id,
        issued=sample.issued,
        health=sample.health,
        prediction=sample.prediction,
    )


def save(scope, row, action, reference, *, append_receipt=None):
    db, _, actor = scope
    event = m.Audit(
        equipment_id=row.id, actor=actor, action=action, reference=reference
    )
    db.add(event)
    db.flush()
    audit_id = event.id
    if append_receipt is not None:
        append_receipt(db, event)
    db.commit()
    return audit_id


def equipment(scope, key, write=False):
    db, tenant, _ = scope
    row = db.scalar(select(m.Equipment).filter_by(tenant_id=tenant, id=key))
    if row is None:
        raise HTTPException(404, "Unknown equipment")
    if write and row.retired:
        raise HTTPException(409, "Retired equipment")
    return row


def install(app, access, service, *, maintenance_receipts=False):
    prefix = "/api/v1/hardware/tenants/{tenant_id}/equipment"
    item = prefix + "/{equipment_id}"

    def scoped(permission, *, require_read=False):
        def session(
            response: Response,
            grant: ProductSession = Depends(access.require(permission)),
        ):
            response.headers["Cache-Control"] = "private, no-store"
            if require_read and (
                "hardware.read" not in grant.permissions
                or (access.licenses is not None
                    and not access.licenses.permits(grant.tenant, "hardware.read"))
            ):
                raise HTTPException(403, "Equipment read access required")
            if "platform.owner" not in grant.permissions:
                raise HTTPException(403, "Owner required")
            try:
                tenant, actor = UUID(grant.tenant), UUID(grant.subject)
            except ValueError:
                raise HTTPException(403, "Invalid identity") from None
            with service.sessions() as db:
                stmt = select(m.Account).filter_by(tenant_id=tenant)
                if permission != "hardware.read":
                    stmt = stmt.with_for_update()
                if db.scalar(stmt) is None:
                    raise HTTPException(403, "Hardware account required")
                yield db, tenant, actor

        return Depends(session)

    def equipment_revision():
        return (
            select(func.count(m.Audit.id))
            .where(m.Audit.equipment_id == m.Equipment.id)
            .correlate(m.Equipment)
            .scalar_subquery()
        )

    read = scoped("hardware.read")
    manage = scoped("hardware.manage")
    install_registration(app, read, scoped("hardware.manage", require_read=True), service)

    @app.get(prefix)
    def listing(scope=read):
        db, tenant, _ = scope
        return [
            inventory(row)
            for row in db.scalars(
                select(m.Equipment)
                .filter_by(tenant_id=tenant)
                .order_by(m.Equipment.tag)
            )
        ]

    @app.post(prefix, status_code=201)
    def register(payload: Registration, scope=manage):
        db, tenant, _ = scope
        tag = payload.tag.upper()
        if db.scalar(
            select(m.Equipment.id)
            .filter_by(tenant_id=tenant)
            .where(
                (m.Equipment.tag == tag) | (m.Equipment.server_id == payload.server_id)
            )
        ):
            raise HTTPException(409, "Equipment already registered")
        binding = service.binding(tenant, payload.server_id)
        row = m.Equipment(
            tenant_id=tenant, tag=tag, server_id=payload.server_id, name=binding.name
        )
        db.add(row)
        db.flush()
        result = inventory(row)
        save(scope, row, "register", row.id)
        return result

    @app.get(item)
    def detail(equipment_id: UUID, scope=read):
        db, _, _ = scope
        row = equipment(scope, equipment_id)
        samples = db.scalars(
            select(m.Reading)
            .filter_by(equipment_id=row.id)
            .order_by(m.Reading.issued.desc())
            .limit(96)
        )
        incidents = db.scalars(
            select(m.Incident)
            .filter_by(equipment_id=row.id)
            .order_by(m.Incident.opened.desc())
            .limit(96)
        )
        maintenance_active = (row.maintenance_until or 0) > int(time())
        return dict(
            **inventory(row),
            readings=[report(x) for x in samples],
            incidents=[
                dict(
                    id=x.id,
                    opened=x.opened,
                    resolved=x.resolved,
                    severity=x.severity,
                    summary=x.summary,
                    suppressed=(
                        x.suppressed if x.resolved is not None else maintenance_active
                    ),
                    acknowledged_by=x.acknowledged_by,
                )
                for x in incidents
            ],
        )

    @app.post(item + "/collect")
    def collect(equipment_id: UUID, scope=scoped("hardware.collect")):
        row = equipment(scope, equipment_id, True)
        sample = service.collect(scope[0], row)
        result = report(sample)
        save(scope, row, "collect", sample.id)
        return result

    @app.get(item + "/incidents/{incident_id}/status")
    def incident_status(equipment_id: UUID, incident_id: UUID, scope=read):
        # Read stored evidence even after retirement or a directory outage.
        # Never use a historical acknowledgement after a severity change.
        db, tenant, _ = scope
        matching = (
            select(m.Audit.id)
            .where(
                m.Audit.equipment_id == m.Equipment.id,
                m.Audit.action == "acknowledge",
                m.Audit.reference == m.Incident.id,
                m.Audit.actor == m.Incident.acknowledged_by,
            )
            .correlate(m.Equipment, m.Incident)
            .exists()
        )
        found = db.execute(
            select(m.Equipment, m.Incident, equipment_revision(), matching)
            .join(m.Incident, m.Incident.equipment_id == m.Equipment.id)
            .where(m.Equipment.tenant_id == tenant, m.Equipment.id == equipment_id,
                   m.Incident.id == incident_id)
        ).one_or_none()
        if not found:
            raise HTTPException(404, "Unknown incident")
        row, alert, version, audited = found
        if (
            version < 1 or alert.opened < 1 or alert.severity not in ("high", "critical")
            or (alert.acknowledged_by is not None and not audited)
            or (alert.resolved is not None and alert.resolved <= alert.opened)
            or (row.retired and alert.resolved is None)
        ):
            raise HTTPException(409, "Incident history requires review")
        status = "acknowledged" if audited else "open"
        return dict(
            tenant_id=tenant, equipment_id=row.id, server_id=row.server_id,
            incident_id=alert.id, opened=alert.opened, severity=alert.severity,
            tag=row.tag, revision=version, resolved=alert.resolved,
            status="resolved" if alert.resolved is not None else status,
        )

    @app.post(item + "/incidents/{incident_id}/acknowledge")
    def acknowledge(equipment_id: UUID, incident_id: UUID, scope=manage):
        row = equipment(scope, equipment_id, True)
        service.verify_equipment(row)
        incident = open_incident(scope[0], row)
        if not incident or incident.id != incident_id or incident.acknowledged_by:
            raise HTTPException(409, "Open unacknowledged incident required")
        incident.acknowledged_by = scope[2]
        save(scope, row, "acknowledge", incident_id)
        return {"acknowledged": True}

    def apply_window(scope, row, payload, *, append_receipt=None):
        service.verify_equipment(row)
        if payload.until is not None and not int(time()) < payload.until <= 2147483647:
            raise HTTPException(422, "Invalid maintenance deadline")
        row.maintenance_until = payload.until
        incident = open_incident(scope[0], row)
        if incident is not None:
            incident.suppressed = payload.until is not None
        return save(scope, row, "maintenance", row.id, append_receipt=append_receipt)

    @app.put(item + "/maintenance")
    def maintenance(equipment_id: UUID, payload: Maintenance, scope=manage):
        apply_window(scope, equipment(scope, equipment_id, True), payload)
        return {"until": payload.until}

    window_path = "/api/v1/hardware/tenants/{tenant_id}/maintenance-review"

    def window_snapshot(scope, tag):
        db, tenant, _ = scope
        result = db.execute(
            select(m.Equipment, equipment_revision()).where(
                m.Equipment.tenant_id == tenant, m.Equipment.tag == tag
            )
        ).one_or_none()
        if result is None:
            raise HTTPException(404, "Unknown equipment")
        row, revision = result
        if row.retired or not revision:
            raise HTTPException(409, "Equipment unavailable for maintenance")
        return row, WindowReview(
            tenant_id=tenant, equipment_id=row.id, server_id=row.server_id,
            tag=row.tag, name=row.name, previous=row.maintenance_until,
            revision=revision,
        )

    @app.get(window_path)
    def preview_window(tag: str = Query(pattern="^[A-Z0-9._-]{1,80}$"), scope=read):
        row, snapshot = window_snapshot(scope, tag)
        service.verify_equipment(row)
        return snapshot

    @app.post(window_path)
    def confirm_window(
        payload: WindowChange, scope=scoped("hardware.manage", require_read=True)
    ):
        if payload.tenant_id != scope[1]:
            raise HTTPException(403, "Invalid tenant")
        # Reconstruct the read model while holding the tenant write lock.
        # A start and clear, or a fresh incident, invalidates an older review.
        row, snapshot = window_snapshot(scope, payload.tag)
        if payload.model_dump(exclude={"until"}) != snapshot.model_dump():
            raise HTTPException(409, "Equipment or maintenance review changed")
        if payload.previous == payload.until:
            raise HTTPException(409, "Window unchanged")
        if maintenance_receipts:
            from .maintenance_receipts import append
            try:
                audit_id = apply_window(scope, row, payload, append_receipt=lambda db, event:
                    append(db, change=payload, event=event, actor=scope[2]))
            except DBAPIError:
                scope[0].rollback()
                raise HTTPException(503, "Maintenance confirmation unavailable",
                                    headers={"Cache-Control": "private, no-store"}) from None
        else:
            audit_id = apply_window(scope, row, payload)
        return dict(**payload.model_dump(), audit_id=audit_id)

    if maintenance_receipts:
        from .maintenance_receipts import receipt

        @app.get(window_path + "/receipt")
        def maintenance_receipt(equipment_id: UUID, revision: int = Query(ge=1, le=2147483647),
                                scope=read):
            try:
                return receipt(scope, equipment_id, revision)
            except DBAPIError:
                scope[0].rollback()
                raise HTTPException(503, "Maintenance receipt unavailable",
                                    headers={"Cache-Control": "private, no-store"}) from None

    @app.post(prefix + "/maintenance")
    def review_window(payload: Window, scope=manage):
        row = equipment(scope, payload.equipment_id, True)
        if (row.tag, row.server_id, row.maintenance_until) != (
            payload.tag,
            payload.server_id,
            payload.previous,
        ):
            raise HTTPException(409, "Equipment or maintenance window changed")
        if payload.until == payload.previous:
            raise HTTPException(409, "Window unchanged")
        result = maintenance(payload.equipment_id, payload, scope)
        return dict(
            **result,
            tenant_id=scope[1],
            equipment_id=payload.equipment_id,
            server_id=payload.server_id,
            tag=payload.tag,
        )

    incident_path = "/api/v1/hardware/tenants/{tenant_id}/incident-review"

    def incident_candidate(scope, tag):
        db, tenant, _ = scope
        # Inspect the asset, alert and revision together. The account lock
        # serializes confirmation with collection, maintenance and retirement.
        revision = equipment_revision()
        rows = db.execute(
            select(m.Equipment, m.Incident, revision)
            .select_from(m.Equipment)
            .outerjoin(
                m.Incident,
                (m.Incident.equipment_id == m.Equipment.id)
                & m.Incident.resolved.is_(None),
            )
            .where(m.Equipment.tenant_id == tenant, m.Equipment.tag == tag)
            .limit(2)
        ).all()
        if not rows:
            raise HTTPException(404, "Unknown equipment")
        row, alert, version = rows[0]
        if (
            len(rows) != 1
            or row.retired
            or not version
            or alert is None
            or alert.acknowledged_by is not None
            or alert.severity not in ("critical", "high")
            or not alert.summary.strip()
            or alert.opened < 1
        ):
            raise HTTPException(409, "One open unacknowledged incident required")
        service.verify_equipment(row)
        return (
            row,
            alert,
            IncidentReview(
                tenant_id=tenant,
                equipment_id=row.id,
                tag=row.tag,
                name=row.name,
                server_id=row.server_id,
                revision=version,
                incident_id=alert.id,
                opened=alert.opened,
                summary=alert.summary,
                severity=alert.severity,
                maintenance_until=row.maintenance_until,
            ),
        )

    @app.get(incident_path)
    def preview_incident(tag: str = Query(pattern="^[A-Z0-9._-]{1,80}$"), scope=read):
        return incident_candidate(scope, tag)[2]

    @app.post(incident_path)
    def confirm_incident(
        payload: IncidentReview, scope=scoped("hardware.manage", require_read=True)
    ):
        if payload.tenant_id != scope[1]:
            raise HTTPException(403, "Invalid tenant")
        row, alert, current = incident_candidate(scope, payload.tag)
        if current != payload:
            raise HTTPException(409, "Equipment or incident changed")
        alert.acknowledged_by = scope[2]
        audit_id = save(scope, row, "acknowledge", alert.id)
        return dict(**current.model_dump(), acknowledged=True, audit_id=audit_id)

    review_path = "/api/v1/hardware/tenants/{tenant_id}/retirement"

    def candidate(scope, tag):
        db, tenant, _ = scope
        # Take the asset and its audit revision from a single snapshot. A
        # maintenance start followed by a clear still invalidates prior review.
        revision = equipment_revision()
        result = db.execute(
            select(m.Equipment, revision).where(
                m.Equipment.tenant_id == tenant, m.Equipment.tag == tag
            )
        ).one_or_none()
        if result is None:
            raise HTTPException(404, "Unknown equipment")
        row, version = result
        if row.retired or not version or (row.maintenance_until or 0) > int(time()):
            raise HTTPException(409, "Equipment unavailable for retirement")
        if open_incident(db, row):
            raise HTTPException(409, "Open incident")
        service.verify_equipment(row)
        return row, Retirement(
            tenant_id=tenant,
            equipment_id=row.id,
            server_id=row.server_id,
            tag=row.tag,
            name=row.name,
            revision=version,
        )

    @app.get(review_path)
    def preview_retirement(tag: str = Query(pattern="^[A-Z0-9._-]{1,80}$"), scope=read):
        return candidate(scope, tag)[1]

    @app.post(review_path)
    def confirm_retirement(
        payload: Retirement, scope=scoped("hardware.manage", require_read=True)
    ):
        if payload.tenant_id != scope[1]:
            raise HTTPException(403, "Invalid tenant")
        row, current = candidate(scope, payload.tag)
        if current != payload:
            raise HTTPException(409, "Equipment changed")
        row.retired = True
        audit_id = save(scope, row, "retire", row.id)
        return dict(**current.model_dump(), retired=True, audit_id=audit_id)

    @app.get(item + "/retirement/status")
    def retirement_status(equipment_id: UUID, scope=read):
        """Read the stored outcome without reissuing a command or querying a provider."""
        db, tenant, _ = scope
        unresolved = (
            select(m.Incident.id)
            .where(m.Incident.equipment_id == m.Equipment.id, m.Incident.resolved.is_(None))
            .correlate(m.Equipment)
            .exists()
        )
        # Observe the flag, revision and both receipts in one statement. A
        # concurrent commit must not mix the old inventory with the new audit.
        entries = db.execute(
            select(m.Equipment, equipment_revision(), unresolved, m.Audit)
            .outerjoin(
                m.Audit,
                (m.Audit.equipment_id == m.Equipment.id)
                & m.Audit.action.in_(("register", "retire")),
            )
            .where(m.Equipment.tenant_id == tenant, m.Equipment.id == equipment_id)
            .limit(3)
        ).all()
        if not entries:
            raise HTTPException(404, "Unknown equipment", headers={"Cache-Control": "no-store"})
        row, version, has_incident, _ = entries[0]
        events = [event for _, _, _, event in entries if event is not None]
        registered = [event for event in events if event.action == "register"]
        retired = [event for event in events if event.action == "retire"]
        if (
            len(registered) != 1
            or len(retired) != int(row.retired)
            or any(event.reference != row.id or not event.actor.int or not event.id.int
                   for event in events)
            or (row.retired and (has_incident or retired[0].created_at < registered[0].created_at))
        ):
            raise HTTPException(
                409, "Retirement history requires review", headers={"Cache-Control": "no-store"}
            )
        return dict(
            tenant_id=tenant, equipment_id=row.id, server_id=row.server_id,
            tag=row.tag, name=row.name, revision=version, retired=row.retired,
            audit_id=retired[0].id if retired else None,
        )

    @app.post(item + "/retire")
    def retire(equipment_id: UUID, scope=manage):
        row = equipment(scope, equipment_id, True)
        service.verify_equipment(row)
        if open_incident(scope[0], row):
            raise HTTPException(409, "Open incident")
        row.retired = True
        save(scope, row, "retire", equipment_id)
        return {"retired": True}
