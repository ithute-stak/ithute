from dataclasses import dataclass
import json
from typing import Callable
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import sessionmaker
from . import storage as m


@dataclass(frozen=True)
class Package:
    tenant_id: UUID
    active: bool
    included_domains: int
    included_mailboxes: int


@dataclass(frozen=True)
class Certificate:
    tenant_id: UUID
    domain_id: UUID
    hostname: str
    details: dict


@dataclass(frozen=True)
class Domains:
    sessions: sessionmaker
    package: Callable[[UUID], Package | None]
    txt: Callable[[str], list[str]]
    mail_hostname: str
    autodiscover: str | None = None
    certificate: Callable[[UUID, UUID], Certificate | None] | None = None

    def subscription(self, tenant):
        plan = self.package(tenant)
        if (
            not plan
            or plan.tenant_id != tenant
            or plan.active is not True
            or plan.included_domains < 1
        ):
            raise HTTPException(402, "Active Domains package required")
        return plan


def capacity(db, tenant, plan):
    count = db.scalar(
        select(func.count())
        .select_from(m.Domain)
        .where(m.Domain.tenant_id == tenant, m.Domain.status != m.DomainStatus.archived)
    )
    return count < plan.included_domains


def event(db, domain, actor, action, details):
    db.add(
        m.DomainEvent(
            domain_id=domain.id,
            tenant_id=domain.tenant_id,
            actor_user_id=actor,
            event_type=action,
            metadata_json=json.dumps(details),
        )
    )


def audit(db, tenant, actor, action, row, details):
    db.add(
        m.Audit(
            tenant_id=tenant,
            actor=actor.id,
            action=action,
            resource=row.id,
            details=details,
        )
    )


def domain(scope, key, *, verified=True, platform=False):
    db, tenant, _ = scope
    row = db.scalar(
        select(m.Domain).where(m.Domain.tenant_id == tenant, m.Domain.id == key)
    )
    if not row:
        raise HTTPException(404, "Unknown domain")
    if verified and row.status != m.DomainStatus.verified:
        raise HTTPException(409, "Verified domain required")
    if platform and row.dns_mode != m.DomainDnsMode.platform:
        raise HTTPException(409, "Managed DNS required")
    return row


def snapshot(row):
    return dict(
        id=row.id,
        tenant_id=row.tenant_id,
        name=row.ascii_name,
        status=row.status,
        dns_mode=row.dns_mode,
        mail_enabled=row.mail_enabled,
        verification_record_name=row.verification_record_name,
        revision=row.zone_revision,
    )


def zone(db, row):
    records = db.scalars(
        select(m.Record)
        .where(m.Record.domain_id == row.id)
        .order_by(m.Record.name, m.Record.rtype)
    )
    return {
        "revision": row.zone_revision,
        "published": False,
        "rrsets": [
            dict(
                name=r.name,
                type=r.rtype,
                ttl=r.ttl,
                records=[{"content": v, "disabled": False} for v in r.contents],
            )
            for r in records
        ],
    }
