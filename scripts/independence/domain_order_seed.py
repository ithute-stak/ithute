"""Explicit offline import of closed, unfulfilled manual registrations. No runner."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, or_, select, text

from ithute_domains import storage as m
from ithute_domains.registrar import DOMAIN_RE
from ithute_shared.login.organisations import organisations
from ithute_shared.login.storage import accounts

from .source_contract import freeze_source, require_current_target, require_keys
from .target_contract import require_history_store, require_owner_store

ACTION = "seed.domain.closed.v1"


@dataclass(frozen=True, repr=False)
class ClosedOrderV1:
    key: UUID
    tenant: UUID
    company: str
    creator: UUID
    membership: UUID
    domain: str
    years: int
    status: str
    created: datetime

    def validate(self):
        if (
            any(
                type(v) is not UUID or not v.int
                for v in (self.key, self.tenant, self.creator, self.membership)
            )
            or type(self.company) is not str
            or not 1 <= len(self.company) <= 150
            or self.company.strip() != self.company
            or not self.company.isprintable()
            or type(self.domain) is not str
            or not DOMAIN_RE.fullmatch(self.domain)
            or type(self.years) is not int
            or not 1 <= self.years <= 10
            or type(self.status) is not str
            or self.status not in ("failed", "canceled")
            or type(self.created) is not datetime
            or self.created.utcoffset() is None
        ):
            raise ValueError("Unsupported historical order")


@contextmanager
def _frozen_orders(source):
    with source.connect() as db, db.begin():
        freeze_source(db)
        db.execute(text("""
            LOCK TABLE ONLY public.domain_orders, ONLY public.tenant_memberships,
                ONLY public.tenants, ONLY public.users IN ACCESS SHARE MODE
        """))
        require_keys(
            db,
            ("domain_orders", "tenant_memberships", "tenants", "users"),
            {("tenant_memberships", ("tenant_id", "user_id"))},
            {
                ("domain_orders", "tenant_id", "tenants"),
                ("domain_orders", "created_by_user_id", "users"),
                ("tenant_memberships", "tenant_id", "tenants"),
                ("tenant_memberships", "user_id", "users"),
            },
        )
        if db.scalar(text("""
            SELECT EXISTS (SELECT FROM pg_catalog.pg_constraint
                           WHERE contype='f' AND confrelid='public.domain_orders'::regclass)
        """)):
            raise ValueError("Unmapped order dependency")
        yield db


def snapshot(source, approved):
    """Read one explicitly approved ID from a frozen copy. Never select provider data."""
    if type(approved) is not ClosedOrderV1:
        raise ValueError("Expected a reviewed v1 order")
    approved.validate()
    with _frozen_orders(source) as db:
        return _read_order(db, approved)


def _read_order(db, approved):
    rows = db.execute(
        text("""
        SELECT o.id, t.id, t.name, u.id, m.id, o.domain_name, o.years,
               o.status, o.created_at
        FROM public.domain_orders o
        JOIN public.tenants t ON t.id = o.tenant_id
        JOIN public.users u ON u.id = o.created_by_user_id
        JOIN public.tenant_memberships m ON m.tenant_id = t.id AND m.user_id = u.id
        WHERE o.id = :key AND t.id = :tenant
          AND o.operation = 'register' AND o.provider = 'manual'
          AND o.reseller_id IS NULL AND o.provider_order_id IS NULL
          AND o.response_json IS NULL AND o.status IN ('failed', 'canceled')
          AND t.status::text = 'active' AND t.approved_at <= o.created_at
          AND t.rejected_at IS NULL AND t.rejection_reason IS NULL
          AND u.is_active AND m.status::text = 'active'
          AND m.created_at <= o.created_at AND u.created_at <= o.created_at
          AND NOT EXISTS (
             SELECT 1 FROM public.domain_orders other
             WHERE other.id <> o.id AND other.tenant_id = o.tenant_id
               AND lower(rtrim(btrim(other.domain_name, :padding), '.')) = o.domain_name
               AND other.operation = o.operation
          )
        LIMIT 2
    """),
        {"key": approved.key, "tenant": approved.tenant, "padding": " \t\r\n\f\v"},
    ).all()
    if len(rows) != 1:
        raise ValueError("Missing or ambiguous original order or membership")
    candidate = ClosedOrderV1(*rows[0])
    candidate.validate()
    if candidate != approved:
        raise ValueError("Order changed since review")
    return candidate


def stage(db, batch, approved, *, apply=False, operator=None):
    """Use one caller-owned transaction per reviewed order. Never commit or dispatch."""
    require_current_target(db)
    if (
        not db.in_transaction()
        or type(apply) is not bool
        or type(batch) is not ClosedOrderV1
        or type(approved) is not ClosedOrderV1
        or (
            apply
            and (
                type(operator) is not UUID
                or not operator.int
                or operator == batch.creator
            )
        )
    ):
        raise ValueError("Expected transaction, v1 manifests and independent operator")
    batch.validate()
    approved.validate()
    if batch != approved:
        raise ValueError("Order manifest mismatch")

    def rows(stmt):
        return db.execute(stmt.with_for_update() if apply else stmt).all()

    require_owner_store(db, "domains", m.Account.__table__, apply=apply)
    tenant = str(batch.tenant)
    if rows(
        select(organisations.c.name, organisations.c.active).where(
            organisations.c.tenant == tenant
        )
    ) != [(batch.company, False)]:
        raise ValueError("Inactive matching organisation required")
    if rows(select(m.Account.tenant_id).where(m.Account.tenant_id == batch.tenant)) != [
        (batch.tenant,)
    ]:
        raise ValueError("Missing Domains account")
    if rows(
        select(accounts.c.active, accounts.c.permissions).where(
            accounts.c.tenant == tenant, accounts.c.subject == str(batch.creator)
        )
    ) != [(False, [])]:
        raise ValueError("Inactive creator mapping without permissions required")

    orders = m.DomainOrder.__table__
    audit = m.Audit.__table__
    values = dict(
        id=batch.key,
        tenant_id=batch.tenant,
        domain_name=batch.domain,
        operation="register",
        years=batch.years,
        status=batch.status,
        created_by_user_id=batch.creator,
        created_at=batch.created,
        provider="manual",
        provider_order_id=None,
        response_json=None,
    )
    details = dict(membership=str(batch.membership), status=batch.status)

    def matches():
        existing = rows(
            select(orders).where(
                or_(
                    orders.c.id == batch.key,
                    (orders.c.tenant_id == batch.tenant)
                    & (
                        func.lower(
                            func.rtrim(
                                func.btrim(orders.c.domain_name, " \t\r\n\f\v"), "."
                            )
                        )
                        == batch.domain
                    )
                    & (orders.c.operation == "register"),
                )
            )
        )
        events = rows(
            select(
                audit.c.tenant_id, audit.c.actor, audit.c.details, audit.c.action
            ).where(audit.c.resource == batch.key)
        )
        if not existing and not events:
            return False
        if (
            len(existing) != 1
            or dict(existing[0]._mapping) != values
            or len(events) != 1
            or events[0].action != ACTION
            or events[0].tenant_id != batch.tenant
            or type(events[0].actor) is not UUID
            or not events[0].actor.int
            or events[0].actor == batch.creator
            or events[0].details != details
        ):
            raise ValueError("Order or provenance conflict")
        return True

    with db.begin_nested():
        require_history_store(db, orders, audit, apply=apply)
        existing = matches()
        if apply and not existing:
            db.execute(orders.insert().values(**values))
            db.execute(
                audit.insert().values(
                    tenant_id=batch.tenant,
                    actor=operator,
                    action=ACTION,
                    resource=batch.key,
                    details=details,
                )
            )
            if not matches():
                raise ValueError("Order reconciliation failed")
    return dict(source=1, matched=int(existing), inserted=int(apply and not existing))


@dataclass(frozen=True, repr=False)
class RegistrationHistoryV1:
    """Complete manual registration history for one approved tenant and creator."""

    orders: tuple[ClosedOrderV1, ...]

    def validate(self):
        if type(self.orders) is not tuple or not self.orders:
            raise ValueError("A nonempty reviewed order tuple is required")
        owners, keys, domains = set(), set(), set()
        for order in self.orders:
            if type(order) is not ClosedOrderV1:
                raise ValueError("Expected a reviewed v1 order")
            order.validate()
            owners.add((order.tenant, order.company, order.creator, order.membership))
            keys.add(order.key)
            domains.add(order.domain)
        if (
            len(owners) != 1
            or len(keys) != len(self.orders)
            or len(domains) != len(keys)
        ):
            raise ValueError("Ambiguous registration history")


def snapshot_history(source, approved):
    """Count all orders in scope before extracting just the approved IDs."""
    if type(approved) is not RegistrationHistoryV1:
        raise ValueError("Expected a v1 registration history")
    approved.validate()
    with _frozen_orders(source) as db:
        count = db.scalar(
            text("SELECT count(*) FROM public.domain_orders WHERE tenant_id=:tenant"),
            {"tenant": approved.orders[0].tenant},
        )
        if count != len(approved.orders):
            raise ValueError("Unexpected source order inventory")
        return RegistrationHistoryV1(
            tuple(_read_order(db, order) for order in approved.orders)
        )


def stage_history(db, batch, approved, *, apply=False, operator=None):
    """Accept only an empty destination or an exact replay of the whole history."""
    require_current_target(db)
    if (
        type(batch) is not RegistrationHistoryV1
        or type(approved) is not RegistrationHistoryV1
    ):
        raise ValueError("Expected two v1 registration histories")
    approved.validate()
    batch.validate()
    if batch != approved:
        raise ValueError("Registration history changed since review")
    tenant = batch.orders[0].tenant
    size = len(batch.orders)
    # The first stage takes the product, ownership and history locks. An outer
    # savepoint also unwinds earlier orders if a later row or audit fails.
    with db.begin_nested():
        matched = inserted = 0
        for order, review in zip(batch.orders, approved.orders, strict=True):
            result = stage(db, order, review, apply=apply, operator=operator)
            matched += result["matched"]
            inserted += result["inserted"]
        if matched not in (0, size):
            raise ValueError("Partial registration history")
        order_count = db.scalar(
            select(func.count())
            .select_from(m.DomainOrder)
            .where(m.DomainOrder.tenant_id == tenant)
        )
        audit_count, actors = db.execute(
            select(func.count(), func.count(m.Audit.actor.distinct()))
            .select_from(m.Audit)
            .where(m.Audit.tenant_id == tenant, m.Audit.action == ACTION)
        ).one()
        if (
            order_count != matched + inserted
            or audit_count != order_count
            or actors != int(order_count > 0)
        ):
            raise ValueError("Unexpected destination order or audit inventory")
    return dict(source=size, matched=matched, inserted=inserted)
