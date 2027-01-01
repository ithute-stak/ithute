"""Versioned local developer application receipt, never credential issuance."""

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from . import storage as m
from .service import audit, prepare_request

from .request_contract import (creation_receipt, request_action,
                               RequestHistoryConflict, UnknownReviewedRequest)


def _binding(row):
    return {
        "request_id": str(row.id),
        "tenant_id": str(row.tenant_id),
        "owner_user_id": str(row.owner_user_id),
        "product": row.product,
        "justification": row.justification,
        "status_at_creation": "pending",
        "credential_issued": False,
    }


def _receipt(scope, row):
    db, tenant, _ = scope
    evidence = db.scalars(select(m.AuditLog).where(
        m.AuditLog.tenant_id == tenant,
        m.AuditLog.resource_type == m.Request.__tablename__,
        m.AuditLog.resource_id == str(row.id),
    ).limit(4)).all()
    try:
        return creation_receipt(
            _binding(row), row.status, str(row.reviewer) if row.reviewer is not None else None,
            row.decided_at is not None,
            [(str(event.id), event.action, str(event.actor_user_id)) for event in evidence],
        )
    except UnknownReviewedRequest:
        # The reference exists for this requester, even if the v1 marker is
        # absent. Never suggest an empty slot or permit a new submission.
        raise HTTPException(409, "Reviewed request history requires reconciliation") from None
    except RequestHistoryConflict:
        raise HTTPException(409, "Reviewed request history requires reconciliation") from None


def _owned(scope, request_id):
    db, tenant, actor = scope
    return db.scalar(select(m.Request).where(
        m.Request.tenant_id == tenant,
        m.Request.owner_user_id == actor.id,
        m.Request.id == request_id,
    ))


def read_receipt(scope, request_id):
    row = _owned(scope, request_id)
    if row is None:
        raise HTTPException(404, "Unknown reviewed request")
    return _receipt(scope, row)


def create_reviewed(service, scope, payload):
    """Lock is held by the caller; replay never consults optional entitlement.

    New applications retain legacy eligibility, duplicate and rolling-day rules.
    A reviewed application and both audit events commit atomically. The
    conventional access.request event preserves the existing review workflow.
    """
    db, _, _ = scope
    previous = _owned(scope, payload.request_id)
    if previous is not None:
        receipt = _receipt(scope, previous)
        if (receipt["product"], receipt["justification"]) != (
            payload.product, payload.justification,
        ):
            raise HTTPException(409, "Request reference conflict")
        return receipt
    if not all(char.isprintable() or char == "\n" for char in payload.justification):
        raise HTTPException(422, "Invalid request text")
    row = prepare_request(service, scope, payload)
    row.id = payload.request_id
    try:
        db.add(row)
        db.flush()
        audit(scope, row, "access.request")
        audit(scope, row, request_action(_binding(row)))
        db.flush()
        result = _receipt(scope, row)
        db.commit()
        return result
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Request reference conflict") from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Request could not be confirmed") from None
