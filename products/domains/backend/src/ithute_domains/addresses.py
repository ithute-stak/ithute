"""Tenant-scoped review and insert of one unpublished IPv4 record set."""

from ipaddress import IPv4Address
from uuid import UUID

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, select

from ithute_shared import ProductSession
from . import storage as m
from .ownership import normalize_domain
from .records import validate_record
from .service import audit


class AddressDraft(BaseModel, extra="forbid"):
    domain_id: UUID
    domain: str = Field(min_length=4, max_length=253)
    name: str = Field(min_length=4, max_length=253)
    revision: int = Field(strict=True, ge=0, lt=2147483647)
    ttl: int = Field(strict=True, ge=60, le=86400)
    addresses: list[str] = Field(min_length=1, max_length=8)

    @field_validator("addresses")
    @classmethod
    def distinct_ipv4(cls, values):
        if len(set(values)) != len(values) or any(
            len(v) > 15 or str(IPv4Address(v)) != v for v in values
        ):
            raise ValueError("Distinct IPv4 addresses required")
        return values


def inspect_address(scope, zone, name):
    db, tenant, _ = scope
    try:
        if (
            normalize_domain(zone)[0] != zone
            or normalize_domain(name)[0] != name
            or (name != zone and not name.endswith("." + zone))
        ):
            raise ValueError
    except ValueError:
        raise HTTPException(422, "Use a full name inside this zone") from None

    # One snapshot even if the original zone PUT races a preview. The manage
    # scope already holds the same tenant account lock for all zone writes.
    d, r = m.Domain, m.Record
    rows = db.execute(
        select(d, r)
        .outerjoin(
            r, and_(r.domain_id == d.id, r.name == name, r.rtype.in_(("A", "CNAME")))
        )
        .where(d.tenant_id == tenant, d.ascii_name == zone)
        .limit(2)
    ).all()
    if not rows:
        raise HTTPException(404, "Unknown domain")
    row, record = rows[0]
    if (
        row.status != m.DomainStatus.verified
        or row.ownership_verified_at is None
        or row.dns_mode != m.DomainDnsMode.platform
        or row.zone_revision < 0
    ):
        raise HTTPException(409, "Verified managed zone required")
    if len(rows) != 1 or (record is not None and record.rtype != "A"):
        raise HTTPException(409, "Alias conflict")
    if record is not None:
        try:
            values = record.contents
            if (
                type(values) is not list
                or not 1 <= len(values) <= 100
                or any(type(v) is not str or str(IPv4Address(v)) != v for v in values)
                or len(set(values)) != len(values)
                or not 60 <= record.ttl <= 86400
            ):
                raise ValueError
        except ValueError:
            raise HTTPException(409, "Reconcile the existing address set") from None
    return row, record


def summary(tenant, row, name, record):
    return dict(
        tenant_id=tenant,
        domain_id=row.id,
        domain=row.ascii_name,
        name=name,
        revision=row.zone_revision,
        published=False,
        ttl=record.ttl if record else None,
        addresses=record.contents if record else [],
    )


def install_addresses(app, prefix, access, service, read, manage):
    path = prefix + "/draft-address"

    @app.get(path)
    def review_address(
        domain: str = Query(min_length=4, max_length=253),
        name: str = Query(min_length=4, max_length=253),
        scope=read,
    ):
        row, record = inspect_address(scope, domain, name)
        return summary(scope[1], row, name, record)

    @app.post(path)
    def add_address(
        change: AddressDraft,
        scope=manage,
        reader: ProductSession = Depends(access.require("dns.read")),
    ):
        db, tenant, actor = scope
        if reader.subject != str(actor.id) or reader.tenant != str(tenant):
            raise HTTPException(403, "Domain session mismatch")
        row, existing = inspect_address(scope, change.domain, change.name)
        if (
            existing is not None
            or row.id != change.domain_id
            or row.zone_revision != change.revision
        ):
            raise HTTPException(409, "Review the current zone before adding addresses")
        service.subscription(tenant)
        name, kind, values = validate_record(
            row.ascii_name, change.name, "A", change.addresses
        )
        record = m.Record(
            domain_id=row.id, name=name, rtype=kind, contents=values, ttl=change.ttl
        )
        db.add(record)
        row.zone_revision += 1
        audit(
            *scope,
            "dns.draft",
            row,
            dict(
                name=name,
                type=kind,
                revision=row.zone_revision,
                operation="insert",
                ttl=record.ttl,
                count=len(values),
            )
        )
        result = summary(tenant, row, name, record)
        db.commit()
        return result
