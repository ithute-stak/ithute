"""Explicit offline import of closed, unfulfilled manual registrations. No runner."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, or_, select, text

from ithute_domains import storage as m
from ithute_domains.registrar import DOMAIN_RE
from ithute_shared.login.organisations import organisations
from ithute_shared.login.storage import accounts

from .source_contract import freeze_source, require_current_target, require_keys
from .target_contract import require_history_store, require_owner_store

ACTION = "seed.domain.closed.v1"
HISTORY_ACTION = "seed.domain.closed.v2"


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
    return _stage(db, batch, approved, apply=apply, operator=operator, history=None)


def _stage(db, batch, approved, *, apply, operator, history):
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
    action = ACTION if history is None else HISTORY_ACTION
    details = dict(membership=str(batch.membership), status=batch.status)
    if history is not None:
        details.update(history.evidence(batch.creator))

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
            or events[0].action != action
            or events[0].tenant_id != batch.tenant
            or type(events[0].actor) is not UUID
            or not events[0].actor.int
            or (apply and events[0].actor != operator)
            or events[0].actor == batch.creator
            or (history is not None and events[0].actor != history.operator)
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
                    action=action,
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


@dataclass(frozen=True, repr=False)
class RegistrationCreatorV2:
    creator: UUID
    membership: UUID
    role: str
    user_created: datetime
    joined: datetime


@dataclass(frozen=True, repr=False)
class RegistrationHistoryV2:
    """One complete tenant inventory, independently approved before extraction."""

    orders: tuple[ClosedOrderV1, ...]
    creators: tuple[RegistrationCreatorV2, ...]
    approved_at: datetime
    captured: datetime
    operator: UUID

    def validate(self):
        from ithute_identity.policy import has_permission

        def instant(value):
            return type(value) is datetime and value.utcoffset() is not None

        if (
            type(self.orders) is not tuple
            or not self.orders
            or type(self.creators) is not tuple
            or len(self.creators) < 2
            or not instant(self.approved_at)
            or not instant(self.captured)
            or self.approved_at > self.captured
            or type(self.operator) is not UUID
            or not self.operator.int
        ):
            raise ValueError(
                "Expected an approved multi-creator registration inventory"
            )
        owners, memberships = {}, set()
        for record in self.creators:
            if (
                type(record) is not RegistrationCreatorV2
                or type(record.creator) is not UUID
                or not record.creator.int
                or type(record.membership) is not UUID
                or not record.membership.int
                or record.creator in owners
                or record.membership in memberships
                or record.creator == self.operator
                or type(record.role) is not str
                or not has_permission(record.role, "dns.manage")
                or not instant(record.user_created)
                or not instant(record.joined)
                or not max(record.user_created, self.approved_at)
                <= record.joined
                <= self.captured
            ):
                raise ValueError("Invalid or ambiguous registration authority")
            owners[record.creator] = record
            memberships.add(record.membership)

        keys, domains, used = set(), set(), set()
        for order in self.orders:
            if type(order) is not ClosedOrderV1:
                raise ValueError("Expected a closed manual registration")
            order.validate()
            record = owners.get(order.creator)
            if (
                order.tenant != self.orders[0].tenant
                or order.company != self.orders[0].company
                or order.key in keys
                or order.domain in domains
                or record is None
                or record.membership != order.membership
                or not record.joined <= order.created <= self.captured
            ):
                raise ValueError("Unapproved registration or owner")
            keys.add(order.key)
            domains.add(order.domain)
            used.add(order.creator)
        if used != owners.keys():
            raise ValueError("Unexpected registration authority")

    def evidence(self, creator):
        record = next(row for row in self.creators if row.creator == creator)

        def utc(when):
            return when.astimezone(timezone.utc).isoformat()

        return dict(
            creator=str(creator),
            role=record.role,
            joined=utc(record.joined),
            user_created=utc(record.user_created),
            approved_at=utc(self.approved_at),
            captured=utc(self.captured),
        )


def _read_creator(db, tenant, approved_at, record):
    rows = db.execute(
        text("""
        SELECT u.id, m.id, m.role::text, u.created_at, m.created_at
        FROM public.tenant_memberships m
        JOIN public.users u ON u.id=m.user_id
        JOIN public.tenants t ON t.id=m.tenant_id
        WHERE t.id=:tenant AND t.approved_at=:approved
          AND u.id=:creator AND m.id=:membership
          AND u.is_active AND m.status::text='active'
        LIMIT 2
    """),
        dict(
            tenant=tenant,
            approved=approved_at,
            creator=record.creator,
            membership=record.membership,
        ),
    ).all()
    if len(rows) != 1 or RegistrationCreatorV2(*rows[0]) != record:
        raise ValueError("Registration creator authority changed since review")
    return RegistrationCreatorV2(*rows[0])


def snapshot_history(source, approved):
    """Count all orders in scope before extracting just the approved IDs."""
    if type(approved) not in (RegistrationHistoryV1, RegistrationHistoryV2):
        raise ValueError("Expected a versioned registration history")
    approved.validate()
    with _frozen_orders(source) as db:
        return _history(db, approved)


def _history(db, approved):
    count = db.scalar(
        text("SELECT count(*) FROM public.domain_orders WHERE tenant_id=:tenant"),
        {"tenant": approved.orders[0].tenant},
    )
    if count != len(approved.orders):
        raise ValueError("Unexpected source order inventory")
    orders = tuple(_read_order(db, order) for order in approved.orders)
    if type(approved) is RegistrationHistoryV1:
        return RegistrationHistoryV1(orders)
    creators = tuple(
        _read_creator(db, orders[0].tenant, approved.approved_at, record)
        for record in approved.creators
    )
    return RegistrationHistoryV2(
        orders, creators, approved.approved_at, approved.captured, approved.operator
    )


def stage_history(db, batch, approved, *, apply=False, operator=None):
    """Accept only an empty destination or an exact replay of the whole history."""
    require_current_target(db)
    if type(batch) not in (RegistrationHistoryV1, RegistrationHistoryV2) or type(
        approved
    ) is not type(batch):
        raise ValueError("Expected registration histories of the same version")
    approved.validate()
    batch.validate()
    if batch != approved:
        raise ValueError("Registration history changed since review")
    history = approved if type(approved) is RegistrationHistoryV2 else None
    if (
        history is not None
        and (apply or operator is not None)
        and operator != history.operator
    ):
        raise ValueError("Unapproved registration operator")
    tenant = batch.orders[0].tenant
    size = len(batch.orders)
    # The first stage takes the product, ownership and history locks. An outer
    # savepoint also unwinds earlier orders if a later row or audit fails.
    with db.begin_nested():
        matched = inserted = 0
        for order, review in zip(batch.orders, approved.orders, strict=True):
            result = _stage(
                db, order, review, apply=apply, operator=operator, history=history
            )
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
            .where(
                m.Audit.tenant_id == tenant,
                m.Audit.action.in_((ACTION, HISTORY_ACTION)),
            )
        ).one()
        if (
            order_count != matched + inserted
            or audit_count != order_count
            or actors != int(order_count > 0)
        ):
            raise ValueError("Unexpected destination order or audit inventory")
    return dict(source=size, matched=matched, inserted=inserted)


def stage_rostered_history(db, source, approved, roster, *, apply=False, operator=None):
    """Require the previously staged v1 directory and v2 orders on one frozen source."""
    from . import member_seed

    require_current_target(db)
    if type(apply) is not bool or type(approved) is not RegistrationHistoryV2:
        raise ValueError("Expected reviewed multi-creator history")
    approved.validate()
    member_seed._validate(roster)
    first = approved.orders[0]
    if (
        roster.product != "domains"
        or roster.tenant != first.tenant
        or roster.name != first.company
        or roster.approved != approved.approved_at
        or roster.captured != approved.captured
        or roster.operator != approved.operator
        or (operator != approved.operator if apply else operator is not None)
    ):
        raise ValueError("Different roster and history scope")
    by_id = {row.membership: row for row in roster.rows}
    for creator in approved.creators:
        if by_id.get(creator.membership) != member_seed.MemberV1(
            creator.membership,
            creator.creator,
            creator.role,
            creator.user_created,
            creator.joined,
        ):
            raise ValueError("Creator outside reviewed roster")
    with _frozen_orders(source) as frozen:
        member_seed._verify_source(frozen, roster)
        batch = _history(frozen, approved)
    # Hold the login and audit locks through the order inserts. Missing
    # placeholders always stop this path, including on explicit apply.
    member_seed._target(db, roster, apply=apply, require_existing=True)
    return stage_history(db, batch, approved, apply=apply, operator=operator)
