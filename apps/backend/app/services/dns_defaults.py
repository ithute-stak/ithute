from __future__ import annotations

from dataclasses import dataclass
import os
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.billing import BillingPlan, SubscriptionStatus
from app.models.domains import Domain
from app.services.billing import get_subscription
from app.services.powerdns import PowerDNSClient
from app.services.domains_product import desired_package_records as package_records, merge_defaults


@dataclass(frozen=True)
class PackageDNSProfile:
    plan_id: str
    plan_code: str
    plan_name: str
    currency: str
    monthly_price_minor: int
    included_domains: int
    included_mailboxes: int
    included_storage_mb: int
    subscription_status: str
    records: list[dict]


def _plan_for_tenant(db: Session, tenant_id: UUID) -> tuple[object, BillingPlan]:
    subscription = get_subscription(db, tenant_id)
    if subscription is None:
        raise ValueError("Organization has no hosting subscription")
    plan = db.get(BillingPlan, subscription.plan_id)
    if plan is None or not plan.is_active:
        raise ValueError("Organization hosting package is unavailable")
    if subscription.status == SubscriptionStatus.canceled:
        raise ValueError("Organization hosting subscription is canceled")
    return subscription, plan


def _autodiscover_hostname() -> str | None:
    value = os.getenv("API_HOSTNAME", "").strip().rstrip(".").lower()
    if not value or "." not in value:
        return None
    return value


def desired_package_records(domain: Domain, plan: BillingPlan) -> list[dict]:
    return package_records(domain, plan, settings.mail_hostname, _autodiscover_hostname())


def package_dns_profile(db: Session, domain: Domain) -> PackageDNSProfile:
    subscription, plan = _plan_for_tenant(db, domain.tenant_id)
    return PackageDNSProfile(
        plan_id=str(plan.id),
        plan_code=plan.code,
        plan_name=plan.name,
        currency=plan.currency,
        monthly_price_minor=plan.monthly_price_minor,
        included_domains=plan.included_domains,
        included_mailboxes=plan.included_mailboxes,
        included_storage_mb=plan.included_storage_mb,
        subscription_status=subscription.status.value,
        records=desired_package_records(domain, plan),
    )


def apply_package_dns_defaults(
    db: Session,
    domain: Domain,
    *,
    client: PowerDNSClient | None = None,
) -> dict:
    """Add missing package defaults without overwriting customer DNS.

    Existing RRsets win. SPF is the only shared RRset we extend, and even there
    unrelated TXT values are preserved. CNAME conflicts are reported and left
    untouched. This makes repeated Auto-generate clicks idempotent and safe for
    staged migrations.
    """
    profile = package_dns_profile(db, domain)
    dns = client or PowerDNSClient()
    zone = dns.get_zone(domain.ascii_name)
    generated, skipped = merge_defaults(
        domain, profile.records, zone, settings.powerdns_default_ttl, dns.replace_rrset,
    )
    if generated:
        dns.rectify_zone(domain.ascii_name)

    return {
        "package": {
            "id": profile.plan_id,
            "code": profile.plan_code,
            "name": profile.plan_name,
            "currency": profile.currency,
            "monthly_price_minor": profile.monthly_price_minor,
            "included_domains": profile.included_domains,
            "included_mailboxes": profile.included_mailboxes,
            "included_storage_mb": profile.included_storage_mb,
            "subscription_status": profile.subscription_status,
        },
        "generated": generated,
        "skipped": skipped,
        "dkim": "generated after ownership verification by mail DNS reconciliation" if domain.mail_enabled and profile.included_mailboxes > 0 else "not applicable",
    }
