"""Offline v3 rehearsal for complete customer-canceled manual registrations."""

import json
from hashlib import sha256
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select, text

from ithute_domains import storage as m
from ithute_identity.policy import has_permission

from . import member_seed
from .domain_order_seed import ClosedOrderV1, _frozen_orders
from .source_contract import require_current_target, require_keys
from .target_contract import (
    require_history_store,
    require_owner_store,
    require_product_store,
)


@dataclass(frozen=True, repr=False)
class CancellationV3:
    order: ClosedOrderV1
    creation_event: UUID
    cancel_event: UUID
    cancel_transaction: datetime
    canceled: datetime


@dataclass(frozen=True, repr=False)
class CanceledHistoryV3:
    roster: member_seed.RosterV1
    attempts: tuple[CancellationV3, ...]

    def validate(self):
        roster = self.roster
        member_seed._validate(roster)
        if (
            roster.product != "domains"
            or type(self.attempts) is not tuple
            or not self.attempts
        ):
            raise ValueError("Expected reviewed Domains cancellations")
        owners = {r.user: r for r in roster.rows}
        seen = {
            roster.operator,
            roster.tenant,
            *owners,
            *(r.membership for r in roster.rows),
        }
        closed = {}
        for entry in self.attempts:
            if (
                type(entry) is not CancellationV3
                or type(entry.order) is not ClosedOrderV1
            ):
                raise ValueError("Expected v3 cancellation")
            order = entry.order
            order.validate()
            for key in (order.key, entry.creation_event, entry.cancel_event):
                if type(key) is not UUID or not key.int or key in seen:
                    raise ValueError("Missing or ambiguous identifier")
                seen.add(key)
            owner = owners.get(order.creator)
            if (
                order.tenant != roster.tenant
                or order.company != roster.name
                or order.status != "canceled"
                or not owner
                or owner.membership != order.membership
                or not has_permission(owner.role, "dns.manage")
                or not member_seed._aware(entry.cancel_transaction)
                or not member_seed._aware(entry.canceled)
                or not owner.joined
                <= order.created
                < entry.cancel_transaction
                <= entry.canceled
                <= roster.captured
                or (order.domain in closed and closed[order.domain] >= order.created)
            ):
                raise ValueError("Unapproved, open or overlapping registration")
            closed[order.domain] = entry.canceled


def _utc(when):
    return when.astimezone(timezone.utc).isoformat()


def _verify(db, history):
    """Compare the two route-specific receipts in place. Do not export responses."""
    member_seed._verify_source(db, history.roster)
    db.execute(text("LOCK TABLE ONLY public.audit_logs IN ACCESS SHARE MODE"))
    require_keys(db, ("audit_logs",), set(), set())
    if db.scalar(text("""
        SELECT EXISTS (SELECT FROM pg_catalog.pg_constraint
         WHERE contype='f' AND 'public.audit_logs'::regclass IN (conrelid,confrelid))
    """)):
        raise ValueError("Unmapped audit dependency")
    tenant = history.roster.tenant
    scope = dict(tenant=tenant, resources=[e.order.key.hex for e in history.attempts])
    if (
        db.scalar(
            text("""
        SELECT count(*) FROM public.domain_orders WHERE tenant_id=:tenant
    """),
            scope,
        )
        != len(history.attempts)
        or db.scalar(
            text("""
        SELECT count(*) FROM public.audit_logs
        WHERE (tenant_id=:tenant AND (resource_type='domain_order' OR action LIKE 'domain.order.%'))
           OR lower(regexp_replace(resource_id,'[{}[:space:]-]', '', 'g')) = ANY(CAST(:resources AS text[]))
    """),
            scope,
        )
        != 2 * len(history.attempts)
    ):
        raise ValueError("Incomplete registration or audit inventory")
    for entry in history.attempts:
        o = entry.order
        # These strings are the exact representations from domain_orders._audit
        # and cancel_domain_order. Unknown fields or provider replies fail closed.
        params = dict(
            tenant=tenant,
            key=o.key,
            creator=o.creator,
            name=o.domain,
            years=o.years,
            created=o.created,
            creation=entry.creation_event,
            cancel=entry.cancel_event,
            tx=entry.cancel_transaction,
            metadata=json.dumps(
                dict(operation="register", domain=o.domain, years=o.years),
                sort_keys=True,
            ),
            response=json.dumps(
                dict(message="Canceled by customer", canceled_at=_utc(entry.canceled))
            ),
        )
        if not db.scalar(
            text("""
            SELECT EXISTS (
                SELECT FROM public.domain_orders o
                JOIN public.tenants t ON t.id=o.tenant_id
                JOIN public.audit_logs a ON a.resource_id=o.id::text AND a.id=:creation
                JOIN public.audit_logs b ON b.resource_id=o.id::text AND b.id=:cancel
                WHERE o.tenant_id=:tenant AND t.rejection_reason IS NULL
                  AND o.id=:key AND o.created_by_user_id=:creator AND o.created_at=:created
                  AND o.domain_name=:name AND o.years=:years AND o.operation='register'
                  AND o.provider='manual' AND o.reseller_id IS NULL AND o.provider_order_id IS NULL
                  AND o.status='canceled' AND o.response_json=:response
                  AND a.tenant_id=:tenant AND b.tenant_id=:tenant
                  AND a.actor_user_id=:creator AND b.actor_user_id=:creator
                  AND a.resource_type='domain_order' AND b.resource_type='domain_order'
                  AND a.action='domain.order.create' AND b.action='domain.order.cancel'
                  AND a.metadata_json=:metadata AND b.metadata_json='{}'
                  AND a.created_at=o.created_at AND b.created_at=:tx
            )
        """),
            params,
        ):
            raise ValueError("Registration or cancellation evidence differs")


def _projection(history):
    orders, receipts = {}, {}
    roster = history.roster
    seal = member_seed._receipt(roster)
    for entry in history.attempts:
        o = entry.order
        orders[o.key] = dict(
            id=o.key,
            tenant_id=o.tenant,
            domain_name=o.domain,
            operation="register",
            years=o.years,
            provider="manual",
            provider_order_id=None,
            status=o.status,
            response_json=None,
            created_by_user_id=o.creator,
            created_at=o.created,
        )
        for key, kind, when in (
            (entry.creation_event, "create", o.created),
            (entry.cancel_event, "cancel", entry.cancel_transaction),
        ):
            receipts[key] = dict(
                id=key,
                tenant_id=o.tenant,
                actor=o.creator,
                resource=o.key,
                action=f"seed.domain.{kind}.v3",
                created_at=when,
                details=dict(
                    membership=str(o.membership),
                    operator=str(roster.operator),
                    roster=seal,
                    canceled_at=_utc(entry.canceled),
                ),
            )
    # Bind each pair to the full reviewed batch, even when a later replay
    # presents a matching subset of both the restored and original inventories.
    seal = sha256(
        json.dumps(
            [
                sorted(orders.values(), key=lambda row: row["id"]),
                sorted(receipts.values(), key=lambda row: row["id"]),
            ],
            sort_keys=True,
            default=lambda value: (
                _utc(value) if type(value) is datetime else str(value)
            ),
        ).encode()
    ).hexdigest()
    for receipt in receipts.values():
        receipt["details"]["inventory"] = seal
    return orders, receipts


def stage_cancellations(db, source, approved, *, apply=False, operator=None):
    """One isolated tenant. Recheck the complete source and inactive target on replay."""
    require_current_target(db)
    if type(approved) is not CanceledHistoryV3 or type(apply) is not bool:
        raise ValueError("Expected v3 history and explicit apply flag")
    approved.validate()
    roster = approved.roster
    if (apply and (type(operator) is not UUID or operator != roster.operator)) or (
        not apply and operator is not None
    ):
        raise ValueError("Independent registration operator required on apply only")
    with _frozen_orders(source) as frozen:
        _verify(frozen, approved)
    member_seed._target(db, roster, apply=apply, require_existing=True)
    require_owner_store(db, "domains", m.Account.__table__, apply=apply)
    require_product_store(db, "domains", m.Domain.__table__, apply=apply)
    if db.scalar(select(m.Domain.id).limit(1)) is not None:
        raise ValueError("Unexpected existing domain claim")
    if db.execute(select(m.Account.tenant_id)).all() != [(roster.tenant,)]:
        raise ValueError("Single Domains account required")
    orders, events = _projection(approved)
    order_table, audit = m.DomainOrder.__table__, m.Audit.__table__
    require_history_store(db, order_table, audit, apply=apply)

    def inventory(table, expected):
        seen = 0
        for row in db.execute(
            select(table).execution_options(yield_per=128)
        ).mappings():
            if row != expected.get(row["id"]):
                raise ValueError("Unapproved registration or receipt")
            seen += 1
        return seen

    def counts():
        return inventory(order_table, orders), inventory(audit, events)

    existing = counts()
    size = len(orders)
    complete = (size, len(events))
    if existing not in ((0, 0), complete):
        raise ValueError("Partial cancellation history")
    if apply and existing == (0, 0):
        with db.begin_nested():
            db.execute(order_table.insert(), list(orders.values()))
            db.execute(audit.insert(), list(events.values()))
            if counts() != complete:
                raise ValueError("Cancellation reconciliation failed")
    return dict(
        source=size,
        matched=existing[0],
        inserted=size if apply and not existing[0] else 0,
    )
