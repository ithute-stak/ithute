from __future__ import annotations

import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_platform_owner
from app.core.config import settings
from app.db.session import get_db
from app.models import AuditLog, SecurityApprovalRequest, User
from app.services.security_approvals import now
from app.services.security_policy import SecurityApprovalError, approval_log, decision, request_values


router = APIRouter(prefix="/security/approvals", tags=["security-approvals"])


class ApprovalCreate(BaseModel):
    action: str = Field(min_length=3, max_length=80, pattern=r"^[a-z0-9._:-]+$")
    resource_type: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9._:-]+$")
    resource_id: str = Field(min_length=1, max_length=160)
    payload: dict = Field(default_factory=dict)


def _out(row: SecurityApprovalRequest) -> dict:
    return {
        "id": str(row.id),
        "action": row.action,
        "resource_type": row.resource_type,
        "resource_id": row.resource_id,
        "payload": json.loads(row.payload_json or "{}"),
        "status": row.status,
        "requested_by_user_id": str(row.requested_by_user_id),
        "approved_by_user_id": str(row.approved_by_user_id) if row.approved_by_user_id else None,
        "expires_at": row.expires_at.isoformat(),
        "approved_at": row.approved_at.isoformat() if row.approved_at else None,
        "consumed_at": row.consumed_at.isoformat() if row.consumed_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("")
def list_security_approvals(
    status: str | None = Query(default=None, max_length=24),
    db: Session = Depends(get_db),
    current: User = Depends(require_platform_owner),
):
    statement = select(SecurityApprovalRequest)
    if status:
        statement = statement.where(SecurityApprovalRequest.status == status)
    rows = db.scalars(statement.order_by(SecurityApprovalRequest.created_at.desc()).limit(200)).all()
    return {"items": [_out(row) for row in rows]}


@router.post("", status_code=201)
def request_security_approval(
    payload: ApprovalCreate,
    db: Session = Depends(get_db),
    current: User = Depends(require_platform_owner),
):
    row = SecurityApprovalRequest(**request_values(payload, current.id, now(), settings.security_approval_ttl_minutes))
    db.add(row)
    db.flush()
    db.add(AuditLog(**approval_log(row, current.id, "request")))
    db.commit()
    db.refresh(row)
    return _out(row)


def _decide(db: Session, approval_id: UUID, actor: UUID, *, approve: bool):
    row = db.get(SecurityApprovalRequest, approval_id, with_for_update=True, populate_existing=True)
    pending = row is not None and row.status == "pending"
    try:
        decision(row, actor, now(), approve=approve)
    except SecurityApprovalError as exc:
        if pending and row.status == "expired":
            db.commit()
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    db.add(AuditLog(**approval_log(row, actor, "approve" if approve else "reject")))
    db.commit()
    db.refresh(row)
    return _out(row)


@router.post("/{approval_id}/approve")
def approve_security_approval(
    approval_id: UUID,
    db: Session = Depends(get_db),
    current: User = Depends(require_platform_owner),
):
    return _decide(db, approval_id, current.id, approve=True)


@router.post("/{approval_id}/reject")
def reject_security_approval(
    approval_id: UUID,
    db: Session = Depends(get_db),
    current: User = Depends(require_platform_owner),
):
    return _decide(db, approval_id, current.id, approve=False)
