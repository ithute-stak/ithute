"""Owner-reviewed local asset registration and historical receipt recovery."""

import json
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from . import storage as m


class RegistrationReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: UUID
    equipment_id: UUID
    server_id: UUID
    tag: str = Field(pattern="^[A-Z0-9._-]{1,80}$")
    name: str = Field(min_length=1, max_length=255)


def reviewed_id(tenant, actor, server, tag, name):
    # Stable versioned identifier, not an authentication token. The authenticated
    # tenant, operator, current directory binding and unique audit still bind it.
    return uuid5(NAMESPACE_URL, "ithute.hardware.registration.v1:" + json.dumps(
        [str(tenant), str(actor), str(server), tag, name],
        ensure_ascii=True, separators=(",", ":"),
    ))


def unavailable_receipt(status=404):
    return HTTPException(status, "Registration receipt unavailable",
                         headers={"Cache-Control": "private, no-store"})


def receipt(scope, server, tag):
    db, tenant, actor = scope
    # One statement observes the asset and its registration history together.
    # Other audit events (maintenance, readings, retirement) do not rewrite it.
    found = db.execute(
        select(m.Equipment, m.Audit).outerjoin(
            m.Audit, (m.Audit.equipment_id == m.Equipment.id)
            & (m.Audit.action == "register"),
        ).where(m.Equipment.tenant_id == tenant,
                m.Equipment.server_id == server, m.Equipment.tag == tag).limit(2)
    ).all()
    if not found:
        raise unavailable_receipt()
    row = found[0][0]
    if row.id != reviewed_id(tenant, actor, server, tag, row.name):
        # Legacy registrations and receipts belonging to another operator are
        # not accepted as this actor's reviewed confirmation.
        raise unavailable_receipt()
    event = found[0][1]
    if (len(found) != 1 or event is None or event.actor != actor
            or event.reference != row.id or not event.id.int):
        raise unavailable_receipt(409)
    return dict(tenant_id=tenant, equipment_id=row.id, server_id=row.server_id,
                tag=row.tag, name=row.name, registered=True, audit_id=event.id)


def install_registration(app, read, manage, service):
    path = "/api/v1/hardware/tenants/{tenant_id}/registration-review"

    def conflicts(scope, server, tag):
        db, tenant, _ = scope
        return db.scalars(
            select(m.Equipment.id).where(m.Equipment.tenant_id == tenant,
                (m.Equipment.tag == tag) | (m.Equipment.server_id == server)).limit(2)
        ).all()

    def snapshot(scope, server, tag):
        _, tenant, actor = scope
        if not server.int or not actor.int:
            raise HTTPException(422, "Invalid registration identity")
        name = service.binding(tenant, server).name
        if not name.isprintable():
            raise HTTPException(409, "Equipment name requires review")
        return RegistrationReview(tenant_id=tenant,
            equipment_id=reviewed_id(tenant, actor, server, tag, name),
            server_id=server, tag=tag, name=name)

    @app.get(path)
    def preview(server_id: UUID,
                tag: str = Query(pattern="^[A-Z0-9._-]{1,80}$"), scope=read):
        if conflicts(scope, server_id, tag):
            raise HTTPException(409, "Equipment already registered")
        return snapshot(scope, server_id, tag)

    @app.get(path + "/receipt")
    def lookup_receipt(server_id: UUID,
                       tag: str = Query(pattern="^[A-Z0-9._-]{1,80}$"), scope=read):
        return receipt(scope, server_id, tag)

    @app.post(path)
    def confirm(payload: RegistrationReview, scope=manage):
        db, tenant, actor = scope
        if payload.tenant_id != tenant:
            raise HTTPException(403, "Invalid tenant")
        if payload.equipment_id != reviewed_id(
                tenant, actor, payload.server_id, payload.tag, payload.name):
            raise HTTPException(409, "Registration review changed")
        # A tenant account lock is already held by the existing manage scope.
        # Only an exact confirmed receipt can be replayed without the directory.
        existing = conflicts(scope, payload.server_id, payload.tag)
        if existing:
            if existing != [payload.equipment_id]:
                raise HTTPException(409, "Equipment already registered")
            result = receipt(scope, payload.server_id, payload.tag)
            if any(result[key] != value for key, value in payload.model_dump().items()):
                raise HTTPException(409, "Stored registration changed")
            return result
        if snapshot(scope, payload.server_id, payload.tag) != payload:
            raise HTTPException(409, "Equipment directory changed")
        row = m.Equipment(id=payload.equipment_id, tenant_id=tenant,
                          server_id=payload.server_id, tag=payload.tag, name=payload.name)
        db.add(row)
        try:
            db.flush()
            event = m.Audit(equipment_id=row.id, actor=actor, action="register", reference=row.id)
            db.add(event)
            db.flush()
            result = dict(**payload.model_dump(), registered=True, audit_id=event.id)
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Registration could not be committed") from None
        return result
