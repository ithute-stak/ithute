from dataclasses import dataclass
import json
import re
from .registrar import _out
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
        try:
            plan = self.package(tenant)
        except OSError:
            raise HTTPException(503, "Domain package unavailable") from None
        if (
            plan is not None
            and type(getattr(plan, "included_domains", None)) is not int
        ):
            raise HTTPException(503, "Invalid Domains package limit")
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
    if verified and (row.ownership_verified_at is None or row.zone_revision < 0):
        raise HTTPException(409, "Claim evidence requires reconciliation")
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


@dataclass(frozen=True)
class RegistrarReceipt:
    tenant_id: UUID
    order_id: UUID
    domain_name: str
    operation: str
    years: int
    provider: str
    reference: str
    status: str


def _check_order_history(db, row, *, lock_events=True):
    """Validate the local request and receipt trail before advancing or replaying."""
    conflict = HTTPException(409, "Order history requires reconciliation")
    query = (
        select(m.Audit)
        .where(m.Audit.tenant_id == row.tenant_id, m.Audit.resource == row.id)
        .limit(4)
        .execution_options(populate_existing=True)
    )
    if lock_events:
        query = query.with_for_update()
    events = db.scalars(query).all()
    created = [event for event in events if event.action == "domain.order.create"]
    states = [event for event in events if event.action == "domain.order.status"]
    if (
        len(created) != 1
        or len(states) + 1 != len(events)
        or created[0].actor != row.created_by_user_id
        or created[0].details
        != {"operation": row.operation, "domain": row.domain_name, "years": row.years}
        or type(created[0].details["years"]) is not int
    ):
        raise conflict
    if row.status == "pending":
        if states or row.provider != "manual" or row.provider_order_id is not None:
            raise conflict
        return

    # Direct terminal receipts are legal. Older events predate the predecessor
    # field, so verify their visible transitions without rewriting them.
    if not row.provider_order_id or len(states) not in (1, 2):
        raise conflict
    try:
        recorded = json.loads(row.response_json)
    except (TypeError, ValueError):
        raise conflict from None
    if (
        not isinstance(recorded, dict)
        or recorded.get("receipt_recorded") is not True
        or recorded.get("registrar_automation") is not False
    ):
        raise conflict

    def matches(event, status, previous):
        data = event.details
        return (
            isinstance(data, dict)
            and data.get("status") == status
            and data.get("provider") == row.provider
            and data.get("previous_status", previous) == previous
        )

    if len(states) == 1:
        if not matches(states[0], row.status, "pending"):
            raise conflict
    else:
        processing = [e for e in states if matches(e, "processing", "pending")]
        terminal = [e for e in states if matches(e, row.status, "processing")]
        if (
            row.status == "processing"
            or len(processing) != 1
            or len(terminal) != 1
            or processing[0].created_at > terminal[0].created_at
        ):
            raise conflict


def request_receipt(db, tenant, actor, intent, *, required=True):
    """Compare a single local order ID and reviewed intent, never submit it.

    The caller holds the same tenant-account lock as order creation. Avoid
    disclosing another requester or tenant even if the ID is known.
    """
    row = db.scalar(
        select(m.DomainOrder).where(
            m.DomainOrder.id == intent.order_id,
            m.DomainOrder.tenant_id == tenant,
            m.DomainOrder.created_by_user_id == actor.id,
        ).execution_options(populate_existing=True)
    )
    if row is None:
        if required:
            raise HTTPException(404, "Unknown order request")
        return None
    if (
        row.domain_name != intent.domain_name or row.operation != intent.operation
        or row.years != intent.years or type(row.years) is not int
        or row.status not in {"pending", "processing", "completed", "failed", "canceled"}
        or row.created_at is None
    ):
        raise HTTPException(409, "Order review differs from saved request")
    # The existing manage dependency locks the tenant account before this
    # function, as does reconcile_order before changing order history. Do not
    # require UPDATE on orders or append-only audit merely to compare receipt
    # evidence. The reconciliation mutation retains its own row/event locks.
    _check_order_history(db, row, lock_events=False)
    if row.status == "pending":
        try:
            response = json.loads(row.response_json)
        except (TypeError, ValueError):
            raise HTTPException(409, "Order history requires reconciliation") from None
        if not isinstance(response, dict) or response.get("registrar_automation") is not False:
            raise HTTPException(409, "Order history requires reconciliation")
    return {
        "order_id": row.id, "tenant_id": tenant, "domain_name": row.domain_name,
        "operation": row.operation, "years": row.years, "status": row.status,
        "dispatch_attempted": False,
    }


def reconcile_order(db, tenant, operator, receipt: RegistrarReceipt):
    """Accept a verified adapter receipt only. Never submit an order or alter DNS."""
    if receipt.tenant_id != tenant:
        raise HTTPException(404, "Unknown domain order")
    if (
        db.scalar(
            select(m.Account).where(m.Account.tenant_id == tenant).with_for_update()
        )
        is None
    ):
        raise HTTPException(404, "Unknown domain order")
    row = db.scalar(
        select(m.DomainOrder)
        .where(
            m.DomainOrder.tenant_id == tenant,
            m.DomainOrder.id == receipt.order_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not row:
        raise HTTPException(404, "Unknown domain order")
    if type(receipt.years) is not int:
        raise HTTPException(422, "Invalid registrar duration")
    if (row.domain_name, row.operation, row.years) != (
        receipt.domain_name,
        receipt.operation,
        receipt.years,
    ):
        raise HTTPException(409, "Registrar order mismatch")
    if (
        not isinstance(receipt.reference, str)
        or not isinstance(receipt.provider, str)
        or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", receipt.provider)
        or not re.fullmatch(r"[A-Za-z0-9._-]{1,120}", receipt.reference)
        or receipt.status not in ("processing", "completed", "failed", "canceled")
    ):
        raise HTTPException(422, "Invalid registrar receipt")
    reused = db.scalar(
        select(m.DomainOrder.id).where(
            m.DomainOrder.tenant_id == tenant,
            m.DomainOrder.provider == receipt.provider,
            m.DomainOrder.provider_order_id == receipt.reference,
            m.DomainOrder.id != row.id,
        )
    )
    if reused:
        raise HTTPException(409, "Registrar reference already recorded")
    _check_order_history(db, row)
    if row.provider_order_id:
        if (row.provider, row.provider_order_id) != (
            receipt.provider,
            receipt.reference,
        ):
            raise HTTPException(409, "Registrar reference changed")
        if row.status == receipt.status:
            return _out(row)
    if row.status not in ("pending", "processing"):
        raise HTTPException(409, "Final order cannot be changed")
    previous = row.status
    row.status = receipt.status
    row.provider = receipt.provider
    row.provider_order_id = receipt.reference
    row.response_json = json.dumps(
        {"registrar_automation": False, "receipt_recorded": True}
    )
    audit(
        db,
        tenant,
        operator,
        "domain.order.status",
        row,
        {"status": row.status, "provider": row.provider, "previous_status": previous},
    )
    db.flush()
    return _out(row)
