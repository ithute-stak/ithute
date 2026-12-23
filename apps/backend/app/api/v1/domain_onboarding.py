from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_tenant_permission
from app.core.config import settings
from app.db.session import get_db
from app.models import User
from app.models.domains import Domain, DomainDnsMode, DomainVerificationMethod
from app.services.billing import billing_summary, entitlement_decision
from app.services.domain_discovery import inspect_existing_records, inspect_nameservers
from app.services.domains import normalize_domain
from app.api.v1.domains import _domain_or_404
from app.api.v1.mailboxes import MailboxCreate, create_mailbox
from app.models.domains import DomainStatus
from app.services.domain_mail_health import domain_mail_health

router = APIRouter(tags=["domain-onboarding"])


class DomainInspectionRequest(BaseModel):
    name: str = Field(min_length=1, max_length=320)
    dns_mode: DomainDnsMode = DomainDnsMode.platform


@router.post("/tenants/{tenant_id}/domain-onboarding/inspect")
def inspect_domain_onboarding(
    tenant_id: UUID,
    payload: DomainInspectionRequest,
    db: Session = Depends(get_db),
    current: User = Depends(get_current_user),
):
    require_tenant_permission(tenant_id, "dns.manage", db, current)
    try:
        ascii_name, unicode_name = normalize_domain(payload.name)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    existing = db.scalar(select(Domain).where(Domain.ascii_name == ascii_name))
    claim_status = "available"
    if existing is not None:
        claim_status = "this_organization" if existing.tenant_id == tenant_id else "another_organization"

    platform_nameservers = [settings.nameserver_1, settings.nameserver_2]
    discovery = inspect_nameservers(ascii_name, platform_nameservers)
    records = inspect_existing_records(ascii_name)
    billing = billing_summary(db, tenant_id)
    entitlement = entitlement_decision(db, tenant_id, "domain")

    usage = entitlement.get("usage") or {}
    limits = entitlement.get("limits") or {}
    used_domains = int(usage.get("domains", 0))
    domain_limit = limits.get("domains")
    remaining = max(0, int(domain_limit) - used_domains) if domain_limit is not None else None

    wants_platform = payload.dns_mode == DomainDnsMode.platform
    platform_ready = bool(discovery["platform_nameservers_configured"])
    has_external_nameservers = bool(
        discovery["lookup_status"] == "found"
        and discovery["current_nameservers"]
        and not discovery["already_on_platform_nameservers"]
    )
    record_classification_ready = records["record_lookup_status"] != "resolver_error"
    has_existing_external_dns = bool(
        wants_platform
        and has_external_nameservers
        and records["has_existing_dns_records"]
    )

    # Ownership proof and DNS cutover are deliberately separate. If a managed
    # domain is already delegated to Cloudflare, Zeecom or another external DNS
    # provider, prove control there with a TXT record while that DNS stays live.
    # Keep managed DNS fail-closed when Ithute's public nameservers are not ready.
    verification_method = (
        DomainVerificationMethod.txt
        if payload.dns_mode == DomainDnsMode.external or (wants_platform and platform_ready and has_external_nameservers)
        else DomainVerificationMethod.nameserver
    )
    change_required = bool(
        wants_platform
        and platform_ready
        and not discovery["already_on_platform_nameservers"]
    )

    if wants_platform:
        ns1 = settings.nameserver_1.strip().rstrip(".")
        ns2 = settings.nameserver_2.strip().rstrip(".")
        if not platform_ready:
            next_step = (
                "Managed PowerDNS onboarding is temporarily unavailable because real public Ithute nameserver hostnames are not configured. "
                "Keep the registrar nameservers unchanged; configure the platform nameservers first."
            )
        elif discovery["already_on_platform_nameservers"]:
            next_step = (
                f"The domain is already delegated to {ns1} and {ns2}. Ensure the staged PowerDNS zone contains the required records, then click Verify. "
                "Ownership is proved from the registrar delegation; no TXT record is required."
            )
        elif has_existing_external_dns:
            record_list = ", ".join(records["existing_record_types"])
            provider = discovery["current_provider"] or "the current DNS provider"
            next_step = (
                f"Existing DNS records were detected ({record_list}) at {provider}. Publish the one-time Ithute TXT ownership record there and verify ownership while the current nameservers stay unchanged. "
                f"Then add/import all existing records into the staged PowerDNS zone. When the staged zone is ready, change the registrar nameservers to {ns1} and {ns2}."
            )
        elif has_external_nameservers:
            provider = discovery["current_provider"] or "the current DNS provider"
            next_step = (
                f"Current authoritative nameservers were detected at {provider}. Publish the one-time Ithute TXT ownership record there and verify ownership before cutover. "
                f"Keep those nameservers active while you prepare the staged PowerDNS zone; when ready, change the registrar nameservers to {ns1} and {ns2}."
            )
        elif not record_classification_ready:
            next_step = (
                "The current child DNS is not answering reliably, but managed DNS can still be staged safely. Add the domain and prepare its PowerDNS records first, "
                f"then change the registrar nameservers to {ns1} and {ns2}. Ownership is verified from the parent-zone delegation."
            )
        else:
            next_step = (
                "No active external authoritative DNS was detected. Add the domain and prepare the staged PowerDNS zone and records first, "
                f"then set the registrar nameservers to {ns1} and {ns2}, wait for propagation, and click Verify. "
                "Ownership is proved by nameserver delegation; no TXT record is required."
            )
    else:
        next_step = (
            "Keep the current external nameservers. TXT ownership verification is required because another DNS provider remains authoritative. "
            "Publish the ownership TXT and any later MX/SPF/DKIM/DMARC records at that provider."
        )

    return {
        "ascii_name": ascii_name,
        "unicode_name": unicode_name,
        "claim_status": claim_status,
        "requested_dns_mode": payload.dns_mode.value,
        **discovery,
        **records,
        "record_classification_ready": record_classification_ready,
        "nameserver_change_required": change_required,
        "verification_method": verification_method.value,
        "txt_required": verification_method == DomainVerificationMethod.txt,
        "has_existing_external_dns": has_existing_external_dns,
        "next_step": next_step,
        "package": billing.get("subscription"),
        "package_usage": billing.get("usage") or usage,
        "domain_capacity": {
            "allowed": bool(entitlement.get("allowed")),
            "reason": entitlement.get("reason"),
            "used": used_domains,
            "limit": domain_limit,
            "remaining": remaining,
        },
    }


_MAIL_CHECKS = ("ownership", "delegation", "mx", "spf", "dkim", "dmarc")


def _setup_progress(db: Session, domain: Domain) -> dict:
    if domain.dns_mode != DomainDnsMode.platform or not domain.mail_enabled:
        raise HTTPException(409, "Enable Ithute DNS and email for this domain in Domains first.")
    if domain.status not in (DomainStatus.verified, DomainStatus.pending_verification):
        raise HTTPException(409, "This domain is inactive.")
    verified = domain.status == DomainStatus.verified and domain.ownership_verified_at is not None
    health = domain_mail_health(db, domain) if verified else {}
    checks = {item["id"]: item["status"] == "healthy" for item in health.get("checks", [])}
    delegation = next((item for item in health.get("checks", []) if item["id"] == "delegation"), {})
    expected = [settings.nameserver_1, settings.nameserver_2]
    def normalize(values):
        return {str(value).lower().rstrip(".") for value in values}
    exact = len(normalize(expected)) == 2 and normalize(delegation.get("observed") or []) == normalize(expected)
    checks["ownership"] = verified and checks.get("ownership", False)
    checks["delegation"] = checks.get("delegation", False) and exact
    return {
        "nameservers": expected,
        "published": bool(health.get("dkim_selector")),
        "ready": verified and all(checks.get(key) for key in _MAIL_CHECKS),
        "checks": {key: bool(checks.get(key)) for key in _MAIL_CHECKS},
    }


@router.get("/tenants/{tenant_id}/domain-onboarding/{domain_id}/imail")
def imail_progress(tenant_id: UUID, domain_id: UUID, db: Session = Depends(get_db),
                   current: User = Depends(get_current_user)):
    require_tenant_permission(tenant_id, "dns.read", db, current)
    return _setup_progress(db, _domain_or_404(db, tenant_id, domain_id))


@router.post("/tenants/{tenant_id}/domain-onboarding/{domain_id}/imail", status_code=201)
def imail_create(tenant_id: UUID, domain_id: UUID, payload: MailboxCreate,
                 db: Session = Depends(get_db), current: User = Depends(get_current_user)):
    require_tenant_permission(tenant_id, "mail.manage", db, current)
    if payload.domain_id != domain_id:
        raise HTTPException(422, "Mailbox domain does not match the selected domain.")
    if not imail_progress(tenant_id, domain_id, db, current)["ready"]:
        raise HTTPException(409, "Ownership and public mail DNS must be verified first.")
    return create_mailbox(tenant_id, payload, db, current)
