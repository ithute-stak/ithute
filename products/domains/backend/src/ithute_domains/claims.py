from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from .ownership import (
    normalize_domain,
    record_name,
    new_verification_token,
    token_hash,
    verification_value,
)


def create_claim(
    db,
    tenant_id,
    current,
    payload,
    *,
    models,
    require_entitlement,
    choose_method,
    add_domain_event,
    audit,
):
    try:
        require_entitlement(db, tenant_id, "domain")
    except ValueError as exc:
        raise HTTPException(
            status_code=402, detail=f"Billing entitlement denied: {exc}"
        ) from exc
    try:
        ascii_name, unicode_name = normalize_domain(payload.name)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    existing = db.scalar(
        select(models.Domain).where(models.Domain.ascii_name == ascii_name)
    )
    if existing:
        if existing.tenant_id == tenant_id:
            raise HTTPException(
                status_code=409, detail="Domain already exists in this organization"
            )
        raise HTTPException(
            status_code=409, detail="Domain is already claimed by another organization"
        )

    # Recompute the ownership policy on the server at creation time. Browser
    # inspection is advisory only. Existing external authoritative DNS uses TXT
    # before cutover; new/undelegated managed DNS uses Ithute NS delegation.
    verification_method = choose_method(ascii_name, payload.dns_mode)

    token = new_verification_token()
    domain = models.Domain(
        tenant_id=tenant_id,
        ascii_name=ascii_name,
        unicode_name=unicode_name,
        dns_mode=payload.dns_mode,
        mail_enabled=payload.mail_enabled,
        notes=payload.notes,
        verification_method=verification_method.value,
        verification_token_hash=token_hash(token),
        verification_token_hint=token[-8:]
        if verification_method == models.DomainVerificationMethod.txt
        else "not-needed",
        verification_record_name=record_name(ascii_name),
        created_by_user_id=current.id,
    )
    db.add(domain)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Domain already exists") from exc
    add_domain_event(
        db,
        domain,
        current.id,
        "domain.created",
        {"ascii_name": ascii_name, "verification_method": verification_method.value},
    )
    audit(
        db,
        tenant_id,
        current,
        "domain.create",
        domain,
        {"ascii_name": ascii_name, "verification_method": verification_method.value},
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Domain already exists") from exc
    db.refresh(domain)
    disclosed = (
        verification_value(token)
        if verification_method == models.DomainVerificationMethod.txt
        else None
    )
    return domain, disclosed
