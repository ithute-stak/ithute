"""Local disabled-client staging, not client activation or credential issuance."""

from hashlib import sha256
import json
import re

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from . import storage as m
from .service import audit


def _row(scope, client_id):
    db, tenant, _ = scope
    return db.scalar(select(m.Client).where(
        m.Client.tenant_id == tenant, m.Client.client_id == client_id
    ))


def _audit_action(request, row):
    binding = {
        "request_id": str(request.id), "tenant_id": str(row.tenant_id),
        "owner_user_id": str(row.owner_user_id), "requested_product": row.product,
        "client_id": row.client_id, "name": row.name, "scopes": row.scopes,
        "active": row.active, "credential_issued": False,
    }
    digest = sha256(json.dumps(binding, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return f"client.stage.{request.id}.{digest}"


def staged_receipt(scope, request, client_id, *, required=True):
    """Compare the original local authorizations and exact staged record.

    The caller holds the existing tenant account lock and has checked current
    product access and the independent persisted approval. No integration
    eligibility lookup or credential/provider action occurs during readback.
    """
    db, tenant, actor = scope
    row = _row(scope, client_id)
    if row is None:
        if not required:
            return None
        raise HTTPException(404, "Unknown staged client")
    evidence = db.execute(select(m.AuditLog.action, m.AuditLog.actor_user_id)
        .where(
            m.AuditLog.tenant_id == tenant,
            m.AuditLog.resource_type == m.Client.__tablename__,
            m.AuditLog.resource_id == str(row.id),
        ).limit(2)).all()
    prefix = f"client.stage.{request.id}."
    if not any(
        event.startswith(prefix) and operator == actor.id
        for event, operator in evidence
    ):
        # Never reveal another operator's receipt, or treat a legacy active
        # client which was later disabled as a staged registration.
        raise HTTPException(404, "Unknown staged client")
    if (
        request.tenant_id != tenant
        or (row.owner_user_id, row.product) != (request.owner_user_id, request.product)
        or row.active is not False
        or not isinstance(row.scopes, list)
        or not row.scopes
        or len(row.scopes) > 50
        or not all(isinstance(value, str) and re.fullmatch(
            r"[a-z][a-z0-9_.:-]{0,99}", value) for value in row.scopes)
        or row.scopes != sorted(set(row.scopes))
        or not 2 <= len(row.name) <= 100
        or not row.name.isprintable()
        or evidence != [(_audit_action(request, row), actor.id)]
        or db.scalar(select(m.Subscription.id).where(
            m.Subscription.tenant_id == tenant, m.Subscription.client == row.id
        ).limit(1)) is not None
    ):
        raise HTTPException(409, "Staged client history requires reconciliation")
    return {
        "request_id": request.id, "tenant_id": tenant,
        "owner_user_id": row.owner_user_id, "requested_product": row.product,
        "client_id": row.client_id, "name": row.name, "scopes": row.scopes,
        "id": row.id, "active": False, "credential_issued": False,
    }


def stage_client(scope, request, payload, approved_client):
    db, tenant, _ = scope
    if (tenant, request.owner_user_id, request.product) != (
        payload.tenant_id, payload.owner_user_id, payload.requested_product,
    ):
        raise HTTPException(409, "Approval details changed")
    if len(set(payload.scopes)) != len(payload.scopes) or not payload.name.isprintable():
        raise HTTPException(422, "Invalid client fields")
    expected = {**payload.model_dump(), "scopes": sorted(payload.scopes)}
    # Same actor, exact reviewed intent and historical receipt only. An
    # unavailable entitlement adapter cannot cause a second write.
    try:
        prior = staged_receipt(scope, request, payload.client_id, required=False)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise HTTPException(409, "Client registration conflict") from None
        raise
    if prior is not None:
        if any(prior[k] != v for k, v in expected.items()):
            raise HTTPException(409, "Client registration conflict")
        return prior

    _, permitted = approved_client(scope, request.id)
    if not set(payload.scopes) <= permitted:
        raise HTTPException(403, "Scope not granted")
    row = m.Client(
        tenant_id=tenant, owner_user_id=request.owner_user_id, product=request.product,
        client_id=payload.client_id, name=payload.name, scopes=expected["scopes"],
        active=False,
    )
    try:
        db.add(row)
        db.flush()
        audit(scope, row, _audit_action(request, row))
        db.flush()
        result = staged_receipt(scope, request, row.client_id)
        db.commit()
        return result
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Staging could not be reconciled") from None
