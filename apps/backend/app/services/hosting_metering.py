from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import BillingPlan, HostingDatabase, HostingSource, TenantSubscription

from app.services.hosting_product import (
    _effective_limits, hosting_usage, plan_meter, database_decision, source_decision,
)


def hosting_resource_usage(db: Session, tenant_id: UUID) -> dict[str, int]:
    return hosting_usage(db, tenant_id, HostingDatabase, HostingSource)


def hosting_resource_meter(db: Session, tenant_id: UUID, *, lock_subscription: bool = False) -> dict:
    subscription_query = select(TenantSubscription).where(TenantSubscription.tenant_id == tenant_id)
    if lock_subscription:
        subscription_query = subscription_query.with_for_update()
    subscription = db.scalar(subscription_query)
    usage = hosting_resource_usage(db, tenant_id)
    if subscription is None:
        return {"usage": usage, "limits": None, "subscription_status": None}
    plan = db.get(BillingPlan, subscription.plan_id)
    if plan is None or not plan.is_active:
        return {"usage": usage, "limits": None, "subscription_status": str(subscription.status.value)}
    return plan_meter(usage, plan, str(subscription.status.value))


def database_allocation_allowed(db: Session, tenant_id: UUID, requested_storage_mb: int) -> tuple[bool, str, dict]:
    meter = hosting_resource_meter(db, tenant_id, lock_subscription=True)
    return database_decision(meter, requested_storage_mb)


def source_allocation_allowed(db: Session, tenant_id: UUID, requested_bytes: int) -> tuple[bool, str, dict]:
    meter = hosting_resource_meter(db, tenant_id, lock_subscription=True)
    return source_decision(meter, requested_bytes)
