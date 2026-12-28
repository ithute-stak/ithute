"""Compatibility adapter for existing billing integrations."""

from uuid import UUID
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app import models
from app.core.config import settings
from app.models import (
    ApiKey,
    Domain,
    DomainStatus,
    HostingProject,
    Mailbox,
    MailboxStatus,
)
from app.services.hosting_metering import hosting_resource_usage
from app.services.billing_policy import (
    Billing,
    DEFAULT_PLANS as DEFAULT_PLANS,
    LEGACY_PLAN_CODES as LEGACY_PLAN_CODES,
    calculate_overage as calculate_overage,
    invoice_out as invoice_out,
    verify_webhook_signature as verify_webhook_signature,
)


def tenant_usage(db: Session, tenant_id: UUID) -> dict:
    mailboxes = (
        db.scalar(
            select(func.count(Mailbox.id)).where(
                Mailbox.tenant_id == tenant_id, Mailbox.status != MailboxStatus.archived
            )
        )
        or 0
    )
    domains = (
        db.scalar(
            select(func.count(Domain.id)).where(
                Domain.tenant_id == tenant_id, Domain.status != DomainStatus.archived
            )
        )
        or 0
    )
    allocated_storage_bytes = (
        db.scalar(
            select(func.coalesce(func.sum(Mailbox.quota_bytes), 0)).where(
                Mailbox.tenant_id == tenant_id, Mailbox.status != MailboxStatus.archived
            )
        )
        or 0
    )
    api_keys = (
        db.scalar(
            select(func.count(ApiKey.id)).where(
                ApiKey.tenant_id == tenant_id, ApiKey.revoked_at.is_(None)
            )
        )
        or 0
    )
    hosted_projects = (
        db.scalar(
            select(func.count(HostingProject.id)).where(
                HostingProject.tenant_id == tenant_id
            )
        )
        or 0
    )
    hosting_storage_mb = (
        db.scalar(
            select(func.coalesce(func.sum(HostingProject.storage_mb), 0)).where(
                HostingProject.tenant_id == tenant_id
            )
        )
        or 0
    )
    shared_usage = hosting_resource_usage(db, tenant_id)
    return {
        "mailboxes": int(mailboxes),
        "domains": int(domains),
        "allocated_storage_bytes": int(allocated_storage_bytes),
        "api_keys": int(api_keys),
        "hosted_projects": int(hosted_projects),
        "hosting_storage_bytes": int(hosting_storage_mb) * 1024 * 1024,
        "hosting_database_count": shared_usage["database_count"],
        "hosting_database_storage_bytes": shared_usage["database_storage_bytes"],
        "hosting_source_storage_bytes": shared_usage["source_storage_bytes"],
    }


_service = Billing(tenant_usage, models)
public_plan_query = _service.public_plan_query
ensure_default_plans = _service.ensure_default_plans
capture_usage = _service.capture_usage
get_subscription = _service.get_subscription
assign_subscription = _service.assign_subscription
entitlement_decision = _service.entitlement_decision
generate_invoice = _service.generate_invoice
mark_past_due = _service.mark_past_due
mark_subscription_active = _service.mark_subscription_active
process_payment_event = _service.process_payment_event
billing_summary = _service.billing_summary


def require_entitlement(
    db: Session, tenant_id: UUID, resource: str, requested_storage_bytes: int = 0
) -> None:
    if settings.environment.lower() != "production":
        return
    decision = entitlement_decision(
        db, tenant_id, resource, requested_storage_bytes=requested_storage_bytes
    )
    if not decision["allowed"]:
        raise ValueError(decision["reason"])
