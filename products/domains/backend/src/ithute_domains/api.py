from types import SimpleNamespace
from datetime import timezone
from uuid import UUID
import re
from fastapi import Depends, HTTPException, Query, Response
from ithute_shared import ProductSession
from pydantic import BaseModel, Field, UUID4, field_validator
from sqlalchemy import and_, func, select
from sqlalchemy.exc import IntegrityError
from . import storage as m
from .service import audit, capacity, domain, event, snapshot, zone, request_receipt
from .ownership import check_ownership, confirm
from .claims import create_claim
from .records import validate_record
from .addresses import install_addresses
from .address_replacement import install_address_replacement
from .defaults import desired_package_records, merge_defaults
from .registrar import ALLOWED_OPERATIONS, OWNER_STATUSES, request_order, DomainOrderCreate, _out, _normalize_domain
from .ownership import normalize_domain
from .certificates import _certificate_expiry, _certificate_issuer
from .certificate_review import install_certificate_review


class Claim(BaseModel):
    name: str = Field(max_length=253)
    dns_mode: m.DomainDnsMode = m.DomainDnsMode.platform
    mail_enabled: bool = True
    notes: str | None = Field(None, max_length=2000)


class Draft(BaseModel):
    expected_revision: int = Field(ge=0)
    name: str = Field(max_length=253)
    type: str
    ttl: int = Field(ge=60, le=86400)
    contents: list[str] = Field(min_length=1, max_length=100)


class DraftTTL(BaseModel, extra="forbid"):
    domain_id: UUID
    domain: str = Field(min_length=1, max_length=253, pattern=r"^[a-z0-9.-]+$")
    name: str = Field(min_length=1, max_length=253, pattern=r"^[a-z0-9_.-]+$")
    type: str = Field(pattern=r"^(A|AAAA|CNAME|MX|TXT|CAA|SRV)$")
    revision: int = Field(strict=True, ge=0, lt=2147483647)
    previous: int = Field(strict=True, ge=60, le=86400)
    ttl: int = Field(strict=True, ge=60, le=86400)


class ReviewedOrder(BaseModel, extra="forbid"):
    order_id: UUID4
    domain_name: str = Field(min_length=4, max_length=253)
    operation: str = Field(pattern=r"^(register|renew|transfer_in)$")
    years: int = Field(strict=True, ge=1, le=10)

    @field_validator("domain_name")
    @classmethod
    def canonical_name(cls, value):
        if _normalize_domain(value) != value:
            raise ValueError("Canonical domain name required")
        return value


def install(app, access, service):
    prefix = "/api/v1/domains/tenants/{tenant_id}"
    item = prefix + "/claims/{domain_id}"

    def scoped(permission, *, lock=None):
        def session(
            response: Response,
            grant: ProductSession = Depends(access.require(permission)),
        ):
            response.headers["Cache-Control"] = "private, no-store"
            try:
                tenant = UUID(grant.tenant)
                actor = SimpleNamespace(id=UUID(grant.subject))
            except ValueError:
                raise HTTPException(403, "Invalid identity") from None
            with service.sessions() as db:
                stmt = select(m.Account).where(m.Account.tenant_id == tenant)
                if (permission == "dns.manage" if lock is None else lock):
                    stmt = stmt.with_for_update()
                if db.scalar(stmt) is None:
                    raise HTTPException(403, "Domains account required")
                yield db, tenant, actor

        return Depends(session)

    read = scoped("dns.read")
    manage = scoped("dns.manage")
    install_addresses(app, prefix, access, service, read, manage)
    install_address_replacement(app, prefix, access, service, manage, scoped("dns.manage", lock=False))
    install_certificate_review(app, prefix, access, service, manage, scoped("dns.manage", lock=False))

    @app.post(prefix + "/claims", status_code=201)
    def claim(payload: Claim, scope=manage):
        def require(db, tenant, resource):
            if not capacity(db, tenant, service.subscription(tenant)):
                raise ValueError("Domain limit reached")

        row, value = create_claim(
            *scope,
            payload,
            models=m,
            require_entitlement=require,
            choose_method=lambda *_: m.DomainVerificationMethod.txt,
            add_domain_event=event,
            audit=audit,
        )
        return dict(**snapshot(row), verification_value=value)

    @app.get(prefix + "/claims")
    def claims(scope=read):
        db, tenant, _ = scope
        return [
            snapshot(row)
            for row in db.scalars(select(m.Domain).where(m.Domain.tenant_id == tenant))
        ]

    @app.get(item)
    def detail(domain_id: UUID, scope=read):
        return snapshot(domain(scope, domain_id, verified=False))

    @app.post(item + "/verify")
    def verify(domain_id: UUID, scope=manage):
        db, tenant, actor = scope
        row = domain(scope, domain_id, verified=False)
        if row.status != m.DomainStatus.pending_verification:
            raise HTTPException(409, "No outstanding challenge")
        success, _, error = check_ownership(row, None, service.txt, None, [])
        db.add(
            m.DomainVerificationAttempt(
                domain_id=row.id, actor_user_id=actor.id, success=success, error=error
            )
        )
        if success:
            confirm(row, m.DomainStatus.verified)
        audit(*scope, "domain.verify", row, {"success": success})
        db.commit()
        return {"verified": success}

    @app.get(item + "/zone")
    def records(domain_id: UUID, scope=read):
        return zone(scope[0], domain(scope, domain_id, platform=True))

    @app.put(item + "/zone")
    def edit(domain_id: UUID, payload: Draft, scope=manage):
        db, tenant, _ = scope
        row = domain(scope, domain_id, platform=True)
        service.subscription(tenant)
        if payload.expected_revision != row.zone_revision:
            raise HTTPException(409, "Stale DNS revision")
        try:
            name, kind, values = validate_record(
                row.ascii_name, payload.name, payload.type, payload.contents
            )
            if payload.name.endswith(".") and payload.name.lower() != name + ".":
                raise ValueError("Outside zone")
            if len(name) > 253 or not all(
                re.fullmatch(r"[a-z0-9_-]{1,63}", part) for part in name.split(".")
            ):
                raise ValueError("Invalid owner")
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        types = set(
            db.scalars(
                select(m.Record.rtype).where(
                    m.Record.domain_id == row.id, m.Record.name == name
                )
            )
        )
        if types - {kind} and "CNAME" in types | {kind}:
            raise HTTPException(409, "CNAME conflict")
        db.merge(
            m.Record(
                domain_id=row.id,
                name=name,
                rtype=kind,
                contents=values,
                ttl=payload.ttl,
            )
        )
        row.zone_revision += 1
        audit(
            *scope,
            "dns.draft",
            row,
            dict(name=name, type=kind, revision=row.zone_revision),
        )
        db.commit()
        return zone(db, row)

    def draft_metadata(tenant):
        # Use a single snapshot and never load record contents into these reads.
        d, r = m.Domain, m.Record
        return (
            select(
                d.id.label("domain_id"),
                d.ascii_name.label("domain"),
                d.zone_revision.label("revision"),
                r.name,
                r.rtype.label("type"),
                r.ttl,
            )
            .join_from(d, r, d.id == r.domain_id)
            .where(
                d.tenant_id == tenant,
                d.status == m.DomainStatus.verified,
                d.ownership_verified_at.is_not(None),
                d.zone_revision >= 0,
                d.dns_mode == m.DomainDnsMode.platform,
            )
        )

    @app.get(prefix + "/draft-ttl")
    def draft_times(offset: int = Query(0, ge=0, le=2147483647), scope=read):
        db, tenant, _ = scope
        d, r = m.Domain, m.Record
        query = (
            draft_metadata(tenant)
            .order_by(d.ascii_name, r.name, r.rtype)
            .offset(offset)
            .limit(26)
        )
        rows = db.execute(query).mappings().all()
        return {"items": [dict(row) for row in rows[:25]], "more": len(rows) > 25}

    @app.get(prefix + "/draft-ttl/status")
    def draft_time_status(
        domain_id: UUID,
        name: str = Query(min_length=1, max_length=253, pattern=r"^[a-z0-9_.-]+$"),
        kind: str = Query(alias="type", pattern=r"^(A|AAAA|CNAME|MX|TXT|CAA|SRV)$"),
        scope=read,
    ):
        db, tenant, _ = scope
        # A current-state comparison, not proof of who performed a write.
        d, r = m.Domain, m.Record
        row = db.execute(
            draft_metadata(tenant).where(
                d.id == domain_id,
                r.name == name,
                r.rtype == kind,
            )
        ).mappings().one_or_none()
        if row is None:
            raise HTTPException(404, "Draft record not available")
        return dict(row, published=False)

    @app.post(prefix + "/draft-ttl")
    def revise_time(
        change: DraftTTL,
        scope=manage,
        reader: ProductSession = Depends(access.require("dns.read")),
    ):
        db, tenant, actor = scope
        if reader.subject != str(actor.id) or reader.tenant != str(tenant):
            raise HTTPException(403, "Domain session mismatch")
        # The manage scope serializes this operation with the original zone PUT.
        row = domain(scope, change.domain_id, platform=True)
        service.subscription(tenant)
        if row.ascii_name != change.domain or row.zone_revision != change.revision:
            raise HTTPException(409, "Reload this zone before editing")
        if change.name != row.ascii_name and not change.name.endswith(
            "." + row.ascii_name
        ):
            raise HTTPException(409, "Record outside the selected zone")
        record = db.get(
            m.Record, (row.id, change.name, change.type), with_for_update=True
        )
        if record is None or record.ttl != change.previous:
            raise HTTPException(409, "Reload this draft record")
        if change.ttl == change.previous:
            raise HTTPException(422, "Choose a different cache lifetime")
        record.ttl = change.ttl
        row.zone_revision += 1
        result = dict(change.model_dump(), revision=row.zone_revision, published=False)
        audit(
            *scope,
            "dns.draft.ttl",
            row,
            dict(
                name=change.name,
                type=change.type,
                previous=change.previous,
                ttl=change.ttl,
                revision=row.zone_revision,
            ),
        )
        db.commit()
        return result

    @app.get(item + "/mail-preview")
    def preview(domain_id: UUID, scope=read):
        row = domain(scope, domain_id, platform=True)
        desired = desired_package_records(
            row,
            service.subscription(scope[1]),
            service.mail_hostname,
            service.autodiscover,
        )
        additions, skipped = merge_defaults(
            row, desired, zone(scope[0], row), 300, lambda *_: None
        )
        return dict(
            generated=additions,
            skipped=skipped,
            revision=row.zone_revision,
            published=False,
        )

    def create_order(payload, scope, *, request_id=None, commit=True):
        db, tenant, _ = scope
        plan = service.subscription(tenant)
        existing = db.scalar(
            select(m.Domain).where(m.Domain.ascii_name == payload.domain_name)
        )
        if existing and (
            existing.tenant_id != tenant or existing.status != m.DomainStatus.verified
        ):
            raise HTTPException(409, "Domain unavailable")
        return request_order(
            *scope,
            payload,
            models=m,
            entitlement_decision=lambda *_: {"allowed": capacity(db, tenant, plan)},
            audit=audit,
            request_id=request_id, commit=commit,
        )

    @app.post(prefix + "/orders", status_code=202)
    def order(payload: DomainOrderCreate, scope=manage):
        return create_order(payload, scope)

    def require_order_reader(scope, reader):
        _, tenant, actor = scope
        if reader.subject != str(actor.id) or reader.tenant != str(tenant):
            raise HTTPException(403, "Domain session mismatch")

    @app.post(prefix + "/order-requests")
    def request_reviewed_order(
        intent: ReviewedOrder, scope=manage,
        reader: ProductSession = Depends(access.require("dns.read")),
    ):
        require_order_reader(scope, reader)
        db, tenant, actor = scope
        # Idempotency is the actual order primary key, not name or latest row.
        # Exact replay does not ask an unavailable package/registrar again.
        existing = request_receipt(*scope, intent, required=False)
        if existing is not None:
            return existing
        try:
            create_order(
                DomainOrderCreate(domain_name=intent.domain_name,
                                  operation=intent.operation, years=intent.years),
                scope, request_id=intent.order_id, commit=False,
            )
            receipt = request_receipt(db, tenant, actor, intent)
            db.commit()
            return receipt
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Order request could not be confirmed") from None

    @app.get(prefix + "/order-requests/receipt")
    def reviewed_order_receipt(
        order_id: UUID4,
        domain_name: str = Query(min_length=4, max_length=253),
        operation: str = Query(pattern=r"^(register|renew|transfer_in)$"),
        years: int = Query(ge=1, le=10),
        scope=manage, reader: ProductSession = Depends(access.require("dns.read")),
    ):
        require_order_reader(scope, reader)
        try:
            intent = ReviewedOrder(order_id=order_id, domain_name=domain_name,
                                   operation=operation, years=years)
        except ValueError:
            raise HTTPException(422, "Canonical domain name required") from None
        return request_receipt(*scope, intent)

    @app.get(prefix + "/orders")
    def orders(scope=read):
        db, tenant, _ = scope
        return [
            _out(row)
            for row in db.scalars(
                select(m.DomainOrder).where(m.DomainOrder.tenant_id == tenant)
            )
        ]

    @app.get(prefix + "/order-review")
    def order_review(name: str = Query(min_length=4, max_length=253), scope=read):
        db, tenant, _ = scope
        try:
            if normalize_domain(name)[0] != name:
                raise ValueError
        except ValueError:
            raise HTTPException(422, "Canonical domain name required") from None

        # Keep orders, independent claim evidence and the draft count in one
        # statement. Do not load provider replies, challenges or record contents.
        o, d, r = m.DomainOrder, m.Domain, m.Record
        valid = and_(
            o.status.in_(OWNER_STATUSES), o.operation.in_(ALLOWED_OPERATIONS),
            o.years.between(1, 10), o.created_at.is_not(None),
        )
        history = (
            select(
                o.id, o.operation, o.status, o.years, o.created_at,
                func.count().over().label("total"),
                func.count().filter(valid).over().label("valid_count"),
            )
            .where(o.tenant_id == tenant, o.domain_name == name)
            .order_by(o.created_at.desc(), o.id.desc())
            .limit(8).subquery()
        )
        count = select(func.count()).where(r.domain_id == d.id).correlate(d).scalar_subquery()
        rows = db.execute(
            select(
                history, d.status.label("claim_status"), d.dns_mode, d.zone_revision,
                d.ownership_verified_at, count.label("records"),
            )
            .select_from(m.Account)
            .outerjoin(d, and_(d.tenant_id == m.Account.tenant_id, d.ascii_name == name))
            .outerjoin(history, history.c.id.is_not(None))
            .where(m.Account.tenant_id == tenant)
            .order_by(history.c.created_at.desc(), history.c.id.desc())
            .limit(9)
        ).all()
        if not rows:
            raise HTTPException(403, "Domains account required")
        first = rows[0]
        total = first.total or 0
        if first.total != first.valid_count or len(rows) != max(1, min(8, total)):
            raise HTTPException(409, "Order history requires reconciliation")
        claim = draft = None
        if first.claim_status is not None:
            revision = first.zone_revision
            verified = first.claim_status == m.DomainStatus.verified
            if revision < 0 or (verified and first.ownership_verified_at is None):
                raise HTTPException(409, "Claim evidence requires reconciliation")
            claim = dict(status=first.claim_status, dns_mode=first.dns_mode, revision=revision)
            if verified and first.dns_mode == m.DomainDnsMode.platform:
                draft = dict(revision=revision, published=False, count=first.records)
        items = []
        for row in rows:
            if row.id is None:
                continue
            stamp = row.created_at
            if stamp.tzinfo is not None:
                stamp = stamp.astimezone(timezone.utc)
            items.append(dict(
                id=row.id, operation=row.operation, status=row.status,
                years=row.years, created=stamp.date().isoformat(),
            ))
        return dict(tenant_id=tenant, name=name, total=total, items=items, claim=claim, draft=draft)

    @app.get(item + "/certificate")
    def certificate(domain_id: UUID, scope=read):
        db, tenant, _ = scope
        row = domain(scope, domain_id)
        observation = (
            service.certificate(tenant, row.id) if service.certificate else None
        )
        details = {}
        if observation:
            if (observation.tenant_id, observation.domain_id, observation.hostname) != (
                tenant,
                row.id,
                row.ascii_name,
            ):
                raise HTTPException(502, "Certificate scope mismatch")
            details = observation.details
        expires, days = _certificate_expiry(details)
        return dict(
            issuer=_certificate_issuer(details),
            expires_at=expires,
            days_remaining=days,
            review_pending=db.get(m.RenewalReview, row.id) is not None,
        )

    @app.post(item + "/renewal-review", status_code=202)
    def review(domain_id: UUID, scope=manage):
        db, tenant, actor = scope
        row = domain(scope, domain_id)
        service.subscription(tenant)
        if not db.get(m.RenewalReview, row.id):
            db.add(m.RenewalReview(domain_id=row.id, actor=actor.id))
            audit(*scope, "certificate.review", row, {})
            db.commit()
        return {"status": "pending", "issued": False}
