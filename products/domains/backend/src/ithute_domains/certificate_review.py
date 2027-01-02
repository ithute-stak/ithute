"""One local renewal-review request, never ACME, TLS probing or DNS writes."""
from datetime import timezone
from uuid import uuid4

from fastapi import Depends, HTTPException, Query
from pydantic import UUID4, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from ithute_shared import ProductSession
from . import storage as m
from .ownership import normalize_domain
from .service import domain
from .certificate_contract import RenewalIntent


ACTION = "certificate.review.reviewed"



def error(status, detail):
    return HTTPException(status, detail, headers={"Cache-Control": "private, no-store"})


def stamp(value):
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def current(row, actor, request_id):
    return RenewalIntent(
        request_id=request_id, domain_id=row.id, tenant_id=row.tenant_id, actor_id=actor.id,
        name=row.ascii_name, dns_mode=row.dns_mode.value, verified_at=stamp(row.ownership_verified_at),
        zone_revision=row.zone_revision,
    )


def review_events(db, tenant, resource):
    return db.scalars(select(m.Audit.id).where(
        m.Audit.tenant_id == tenant, m.Audit.resource == resource,
        m.Audit.action.in_(("certificate.review", ACTION)),
    ).limit(2)).all()


def require_unrequested(db, tenant, resource):
    if db.get(m.RenewalReview, resource) is not None or review_events(db, tenant, resource):
        raise error(409, "Renewal review history exists; independently reconcile its reference")


def install_certificate_review(app, prefix, access, service, manage, read_manage):
    def same_reader(scope, grant):
        _, tenant, actor = scope
        if grant.tenant != str(tenant) or grant.subject != str(actor.id):
            raise error(403, "Domain session mismatch")

    @app.get(prefix + "/certificate-review")
    def prepare(
        name: str = Query(min_length=4, max_length=253),
        scope=read_manage, reader: ProductSession = Depends(access.require("dns.read")),
    ):
        same_reader(scope, reader)
        db, tenant, actor = scope
        try:
            if normalize_domain(name)[0] != name:
                raise ValueError
        except ValueError:
            raise error(422, "Canonical domain name required") from None
        key = db.scalar(select(m.Domain.id).where(m.Domain.tenant_id == tenant,
                                                   m.Domain.ascii_name == name))
        if key is None:
            raise error(404, "Unknown domain")
        row = domain(scope, key)
        require_unrequested(db, tenant, key)
        service.subscription(tenant)
        return current(row, actor, uuid4()).model_dump(mode="json")

    @app.post(prefix + "/certificate-review")
    def request_review(
        intent: RenewalIntent, scope=manage,
        reader: ProductSession = Depends(access.require("dns.read")),
    ):
        same_reader(scope, reader)
        db, tenant, actor = scope
        if intent.tenant_id != tenant or intent.actor_id != actor.id:
            raise error(403, "Review scope does not match")
        # The account lock serializes the legacy and reviewed request APIs.
        row = domain(scope, intent.domain_id)
        if current(row, actor, intent.request_id) != intent:
            raise error(409, "Claim changed; obtain a fresh review")
        require_unrequested(db, tenant, row.id)
        service.subscription(tenant)
        try:
            request = m.RenewalReview(domain_id=row.id, actor=actor.id)
            db.add(request)
            db.flush()
            db.refresh(request)
            result = dict(review=intent.model_dump(mode="json"), status="pending", issued=False,
                          requested_at=stamp(request.requested_at))
            db.add(m.Audit(id=intent.request_id, tenant_id=tenant, actor=actor.id,
                           resource=row.id, action=ACTION, details=result))
            db.flush()
            db.commit()
        except IntegrityError:
            db.rollback()
            raise error(409, "Renewal review unconfirmed; check the receipt") from None
        except SQLAlchemyError:
            db.rollback()
            raise error(503, "Renewal review unconfirmed; check the receipt") from None
        return result

    @app.get(prefix + "/certificate-review/receipt")
    def receipt(
        request_id: UUID4, scope=read_manage,
        reader: ProductSession = Depends(access.require("dns.read")),
    ):
        same_reader(scope, reader)
        db, tenant, actor = scope
        audit = db.scalar(select(m.Audit).where(
            m.Audit.id == request_id, m.Audit.tenant_id == tenant,
            m.Audit.actor == actor.id, m.Audit.action == ACTION,
        ))
        if audit is None:
            raise error(404, "Unknown renewal review reference")
        data = audit.details
        try:
            if not isinstance(data, dict) or set(data) != {"review", "status", "issued", "requested_at"}:
                raise ValueError
            intent = RenewalIntent.model_validate(data["review"])
            if (intent.request_id != request_id or intent.tenant_id != tenant
                    or intent.actor_id != actor.id or intent.domain_id != audit.resource
                    or data["status"] != "pending" or data["issued"] is not False):
                raise ValueError
        except (ValueError, TypeError, ValidationError):
            raise error(409, "Renewal history requires independent review") from None
        row = domain(scope, intent.domain_id)
        pending = db.get(m.RenewalReview, row.id)
        all_events = review_events(db, tenant, row.id)
        if (pending is None or pending.actor != actor.id or stamp(pending.requested_at) != data["requested_at"]
                or all_events != [request_id] or current(row, actor, request_id) != intent):
            raise error(409, "Renewal history requires independent review")
        # No package, DNS, TLS or provider call here.
        return data
