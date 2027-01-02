"""Replace only an existing unpublished A record set after an exact review.

The original zone PUT and insert-only address route are unchanged. The
existing product-owned audit row is the immutable reviewed-v1 receipt; no
new schema, startup migration, public DNS or external provider operation.
"""
from uuid import uuid4

from fastapi import Depends, HTTPException, Query
from pydantic import UUID4, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from ithute_shared import ProductSession

from . import storage as m
from .address_replacement_contract import (
    AddressReplacement, AddressReplacementReceipt, AddressReplacementReview,
)
from .addresses import inspect_address
from .service import domain

ACTION = "dns.draft.address.replace.reviewed.v1"


def error(status, detail):
    return HTTPException(status, detail, headers={"Cache-Control": "private, no-store"})


def current(scope, row, record, name, request_id):
    _, tenant, actor = scope
    if record is None or row.zone_revision >= 2147483647:
        raise error(409, "An existing replaceable A record is required")
    try:
        return AddressReplacementReview(
            request_id=request_id, tenant_id=tenant, actor_id=actor.id, domain_id=row.id,
            domain=row.ascii_name, name=name, revision=row.zone_revision,
            ttl=record.ttl, previous=list(record.contents),
        )
    except (ValueError, TypeError, ValidationError):
        raise error(409, "Existing draft requires reconciliation") from None


def install_address_replacement(app, prefix, access, service, manage, read_manage):
    path = prefix + "/draft-address-replacement"

    def same_reader(scope, reader):
        _, tenant, actor = scope
        if reader.tenant != str(tenant) or reader.subject != str(actor.id):
            raise error(403, "Domain session mismatch")

    @app.get(path)
    def prepare(
        domain: str = Query(min_length=4, max_length=253),
        name: str = Query(min_length=4, max_length=253),
        scope=read_manage, reader: ProductSession = Depends(access.require("dns.read")),
    ):
        same_reader(scope, reader)
        row, record = inspect_address(scope, domain, name)
        review = current(scope, row, record, name, uuid4())
        service.subscription(scope[1])
        return review.model_dump(mode="json")

    @app.post(path)
    def replace(
        change: AddressReplacement, scope=manage,
        reader: ProductSession = Depends(access.require("dns.read")),
    ):
        same_reader(scope, reader)
        db, tenant, actor = scope
        review = change.review
        if review.tenant_id != tenant or review.actor_id != actor.id:
            raise error(403, "Review scope does not match")
        # The same tenant account lock as zone PUT, TTL edit and address
        # insertion serializes all write paths. Compare the complete snapshot.
        row, record = inspect_address(scope, review.domain, review.name)
        if current(scope, row, record, review.name, review.request_id) != review:
            raise error(409, "Draft changed; obtain a fresh review")
        service.subscription(tenant)
        result = AddressReplacementReceipt(
            review=review, addresses=change.addresses,
            revision=review.revision + 1, published=False,
        ).model_dump(mode="json")
        try:
            # The A set already exists. Preserve owner, type, TTL and
            # every other set; append the original snapshot and new values.
            record.contents = list(change.addresses)
            row.zone_revision += 1
            db.add(m.Audit(id=review.request_id, tenant_id=tenant, actor=actor.id,
                           resource=row.id, action=ACTION, details=result))
            db.flush()
            db.commit()
        except IntegrityError:
            db.rollback()
            raise error(409, "Replacement unconfirmed; check stored receipt") from None
        except SQLAlchemyError:
            db.rollback()
            raise error(503, "Replacement unconfirmed; check stored receipt") from None
        return result

    @app.get(path + "/receipt")
    def receipt(
        request_id: UUID4, scope=read_manage,
        reader: ProductSession = Depends(access.require("dns.read")),
    ):
        same_reader(scope, reader)
        db, tenant, actor = scope
        stored = db.scalar(select(m.Audit).where(
            m.Audit.id == request_id, m.Audit.tenant_id == tenant,
            m.Audit.actor == actor.id, m.Audit.action == ACTION,
        ))
        if stored is None:
            raise error(404, "Unknown replacement reference")
        try:
            result = AddressReplacementReceipt.model_validate(stored.details)
            review = result.review
            if (review.request_id != request_id or review.tenant_id != tenant
                    or review.actor_id != actor.id or review.domain_id != stored.resource):
                raise ValueError
        except (ValueError, TypeError, ValidationError):
            raise error(409, "Replacement history requires independent review") from None
        # Current claim ownership must still be valid; later draft edits do
        # not invalidate this historical receipt or change its old/new values.
        row = domain(scope, review.domain_id, platform=True)
        if row.ascii_name != review.domain or row.zone_revision < result.revision:
            raise error(409, "Replacement history requires independent review")
        return result.model_dump(mode="json")
