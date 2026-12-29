from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_platform_owner, require_tenant_permission
from app.db.session import get_db
from app import models
from app.models import AuditLog, Domain, DomainOrder, DomainStatus, User
from app.services.billing import entitlement_decision

router = APIRouter(tags=["domain-orders"])

from app.services.domains_product import (
    OPEN_STATUSES, DomainOrderCreate, OwnerDomainOrderPatch, _out, _normalize_domain,
    request_order, change_order,
)


def _audit(db: Session, tenant_id: UUID, current: User, action: str, row: DomainOrder, metadata: dict | None = None) -> None:
    db.add(AuditLog(
        tenant_id=tenant_id,
        actor_user_id=current.id,
        action=action,
        resource_type="domain_order",
        resource_id=str(row.id),
        metadata_json=json.dumps(metadata or {}, sort_keys=True),
    ))


@router.get("/tenants/{tenant_id}/domain-orders")
def list_domain_orders(
    tenant_id: UUID,
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
    current: User = Depends(get_current_user),
):
    require_tenant_permission(tenant_id, "dns.read", db, current)
    rows = db.scalars(
        select(DomainOrder)
        .where(DomainOrder.tenant_id == tenant_id)
        .order_by(DomainOrder.created_at.desc())
        .limit(limit)
    ).all()
    return {"items": [_out(row) for row in rows], "total": len(rows), "registrar_automation": False}


@router.post("/tenants/{tenant_id}/domain-orders", status_code=201)
def create_domain_order(
    tenant_id: UUID,
    payload: DomainOrderCreate,
    db: Session = Depends(get_db),
    current: User = Depends(get_current_user),
):
    require_tenant_permission(tenant_id, "dns.manage", db, current)
    return request_order(db, tenant_id, current, payload, models=models,
                         entitlement_decision=entitlement_decision, audit=_audit)


@router.post("/tenants/{tenant_id}/domain-orders/{order_id}/cancel")
def cancel_domain_order(
    tenant_id: UUID,
    order_id: UUID,
    db: Session = Depends(get_db),
    current: User = Depends(get_current_user),
):
    require_tenant_permission(tenant_id, "dns.manage", db, current)
    row = db.get(DomainOrder, order_id)
    if row is None or row.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="Domain order not found")
    if row.status != "pending":
        raise HTTPException(status_code=409, detail="Only pending domain orders can be canceled by the customer")
    row.status = "canceled"
    row.response_json = json.dumps({"message": "Canceled by customer", "canceled_at": datetime.now(timezone.utc).isoformat()})
    _audit(db, tenant_id, current, "domain.order.cancel", row)
    db.commit()
    db.refresh(row)
    return _out(row)


@router.get("/platform/domain-orders")
def list_platform_domain_orders(
    status: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
    current: User = Depends(require_platform_owner),
):
    query = select(DomainOrder)
    if status:
        query = query.where(DomainOrder.status == status.strip().lower())
    rows = db.scalars(query.order_by(DomainOrder.created_at.desc()).limit(limit)).all()
    return {"items": [_out(row) for row in rows], "total": len(rows), "registrar_automation": False}


@router.patch("/platform/domain-orders/{order_id}")
def update_platform_domain_order(
    order_id: UUID,
    payload: OwnerDomainOrderPatch,
    db: Session = Depends(get_db),
    current: User = Depends(require_platform_owner),
):
    row = db.get(DomainOrder, order_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Domain order not found")
    return change_order(db, row, current, payload, _audit)
