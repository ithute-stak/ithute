"""Review and stage disabled webhook metadata only; no dispatcher or network calls.

Receipts attest the original local record, not provider delivery, current
entitlement or signing-key availability. No raw signing material is accepted.
"""
import re

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from . import storage as m
from .service import Reference, audit
from .webhook_contract import AUDIT_PREFIX, canonical_target, receipt_action

_EVENT = re.compile(r"[a-z][a-z0-9_.:-]{0,99}")


def _client(scope, client_id):
    db, tenant, _ = scope
    return db.scalar(select(m.Client).where(
        m.Client.id == client_id, m.Client.tenant_id == tenant,
    ))


def _events(client):
    if not isinstance(client.scopes, list) or not all(isinstance(s, str) for s in client.scopes):
        raise HTTPException(409, "Client scope history requires reconciliation")
    return sorted({s[7:] for s in client.scopes
                   if s.startswith("events:") and _EVENT.fullmatch(s[7:])})


def preview(scope, client_id, approved_client):
    db, tenant, actor = scope
    client = _client(scope, client_id)
    if not client or client.active is not True:
        raise HTTPException(404, "Unknown active client")
    if client.owner_user_id == actor.id:
        raise HTTPException(403, "Independent reviewer required")
    requests = db.scalars(select(m.Request.id).where(
        m.Request.tenant_id == tenant,
        m.Request.owner_user_id == client.owner_user_id,
        m.Request.product == client.product,
        m.Request.status == "approved",
    ).limit(2)).all()
    if not requests:
        raise HTTPException(403, "Independent approval required")
    if len(requests) != 1:
        raise HTTPException(409, "Approval history requires reconciliation")
    # Reuse the same independent approval, exact decision audit pair and
    # current grant checks as reviewed client registration. Legacy endpoints
    # remain unchanged; only the new reviewed path requires this stronger proof.
    _, permitted = approved_client(scope, requests[0])
    events = [event for event in _events(client) if "events:" + event in permitted]
    if not events:
        raise HTTPException(403, "No authorized events")
    return dict(client=client.id, tenant_id=tenant,
                owner_user_id=client.owner_user_id, requested_product=client.product,
                events=events)


def binding(row):
    return dict(request_id=str(row.id), tenant_id=str(row.tenant_id),
                client=str(row.client), owner_user_id=str(row.owner_user_id),
                requested_product=row.product, event=row.event, target=row.target,
                reference_id=str(row.reference_id), active=row.active,
                delivery_enabled=False)


def audit_action(row):
    return receipt_action(binding(row))


def receipt(scope, request_id, *, required=True):
    db, tenant, actor = scope
    row = db.scalar(select(m.Subscription).where(
        m.Subscription.tenant_id == tenant, m.Subscription.id == request_id))
    if row is None:
        if not required:
            return None
        raise HTTPException(404, "Unknown staged webhook")
    history = db.execute(select(m.AuditLog.action, m.AuditLog.actor_user_id).where(
        m.AuditLog.tenant_id == tenant,
        m.AuditLog.resource_type == m.Subscription.__tablename__,
        m.AuditLog.resource_id == str(row.id),
    ).limit(2)).all()
    if not any(action.startswith(AUDIT_PREFIX) and operator == actor.id
               for action, operator in history):
        raise HTTPException(404, "Unknown staged webhook")
    client = _client(scope, row.client)
    try:
        valid = (
            row.active is False and client is not None
            and (client.owner_user_id, client.product) == (row.owner_user_id, row.product)
            and actor.id != row.owner_user_id
            and row.event in _events(client)
            and canonical_target(row.target) == row.target
            and history == [(audit_action(row), actor.id)]
        )
    except ValueError:
        valid = False
    if not valid:
        raise HTTPException(409, "Staged webhook history requires reconciliation")
    # Historical receipt only: no fresh entitlement/reference fetch and no
    # delivery. A disabled client remains eligible for historical readback.
    return binding(row)


def stage(service, scope, payload, approved_client):
    db, tenant, _ = scope
    if tenant != payload.tenant_id:
        raise HTTPException(403, "Wrong tenant")
    expected = payload.model_dump(mode="json")
    try:
        prior = receipt(scope, payload.request_id, required=False)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise HTTPException(409, "Webhook registration conflict") from None
        raise
    if prior is not None:
        if any(prior.get(k) != v for k, v in expected.items()):
            raise HTTPException(409, "Webhook registration conflict")
        return prior

    details = preview(scope, payload.client, approved_client)
    if (details["owner_user_id"], details["requested_product"]) != (
            payload.owner_user_id, payload.requested_product):
        raise HTTPException(409, "Client review details changed")
    if payload.event not in details["events"]:
        raise HTTPException(403, "Event not authorized")
    wanted = Reference(tenant, payload.owner_user_id, payload.requested_product, payload.reference_id)
    try:
        ref = service.reference(tenant, payload.owner_user_id, payload.requested_product,
                                payload.reference_id)
    except OSError:
        raise HTTPException(503, "Signing reference check unavailable") from None
    if ref != wanted:
        raise HTTPException(404, "Unknown signing reference")

    row = m.Subscription(
        id=payload.request_id, tenant_id=tenant, owner_user_id=payload.owner_user_id,
        product=payload.requested_product, client=payload.client, event=payload.event,
        target=str(payload.target), reference_id=payload.reference_id, active=False,
    )
    try:
        db.add(row)
        db.flush()
        audit(scope, row, audit_action(row))
        db.flush()
        result = receipt(scope, row.id)
        db.commit()
        return result
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Webhook registration conflict") from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Webhook staging unconfirmed. Check the stored reference") from None
