"""Customer Operations profile v1. Explicit offline staging, no startup or connection logic."""

from dataclasses import dataclass, field, fields
from datetime import datetime
from uuid import UUID

from sqlalchemy import or_, select, text
from .source_contract import freeze_source, require_current_target
from ithute_customer_operations.storage import Account, CustomerProfile, AuditLog
from ithute_shared.login.organisations import organisations
from .target_contract import require_history_store, require_owner_store

from .customer_history import require_events
from .customer_source import PROFILE, require_source


@dataclass(frozen=True, repr=False)
class ProfileV1:
    id: UUID
    tenant_id: UUID
    billing_email: str | None
    phone: str | None
    address_line1: str | None
    address_line2: str | None
    city: str | None
    country: str
    company_registration_number: str | None
    tax_number: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class BatchV1:
    rows: tuple[ProfileV1, ...] = field(repr=False)


def allowlist(pairs):
    pairs = tuple(pairs)
    if not pairs or any(
        not isinstance(p, tuple)
        or len(p) != 2
        or not all(isinstance(v, UUID) and v.int for v in p)
        for p in pairs
    ):
        raise ValueError("Expected explicit tenant and profile UUID pairs")
    if any(len({p[i] for p in pairs}) != len(pairs) for i in (0, 1)):
        raise ValueError("Duplicate tenant or profile")
    return dict(pairs)


def snapshot(source, approved):
    """Read only the approved pairs from an isolated, trusted host snapshot."""
    scope = allowlist(approved)
    with source.connect() as db, db.begin():
        freeze_source(db)
        return _read_snapshot(db, scope)


def _read_snapshot(db, scope):
    """Use the caller's frozen transaction for multi-table rehearsals."""
    require_source(db, PROFILE)
    rows = tuple(
        ProfileV1(*row)
        for row in db.execute(
            text("""
        SELECT p.id, p.tenant_id, p.billing_email, p.phone, p.address_line1,
               p.address_line2, p.city, p.country, p.company_registration_number,
               p.tax_number, p.created_at, p.updated_at
        FROM public.customer_profiles p
        JOIN public.tenants t ON t.id = p.tenant_id
        JOIN unnest(CAST(:tenants AS uuid[]), CAST(:profiles AS uuid[]))
            AS permit(tenant_id, profile_id)
          ON permit.tenant_id = p.tenant_id AND permit.profile_id = p.id
        ORDER BY p.tenant_id
    """),
            {"tenants": list(scope), "profiles": list(scope.values())},
        )
    )
    if allowlist((p.tenant_id, p.id) for p in rows) != scope:
        raise ValueError("Incomplete profile snapshot")
    return BatchV1(rows)


def stage(db, batch, approved, *, apply=False, operator=None):
    """Require explicitly approved dependencies. Never create an account or grant access."""
    require_current_target(db)
    if (
        type(apply) is not bool
        or not db.in_transaction()
        or not isinstance(batch, BatchV1)
        or not isinstance(batch.rows, tuple)
        or not all(isinstance(p, ProfileV1) for p in batch.rows)
        or (apply and (not isinstance(operator, UUID) or not operator.int))
    ):
        raise ValueError(
            "Explicit transaction, v1 profiles and apply operator required"
        )
    scope = allowlist(approved)
    if allowlist((p.tenant_id, p.id) for p in batch.rows) != scope:
        raise ValueError("Approved profile ownership differs")
    table = CustomerProfile.__table__
    columns = [f.name for f in fields(ProfileV1)]
    expected = {}
    for row in batch.rows:
        for name in columns:
            value = getattr(row, name)
            column = table.c[name]
            if value is None and column.nullable:
                continue
            if not isinstance(value, column.type.python_type):
                raise ValueError("Invalid field type")
            if isinstance(value, str) and (
                "\x00" in value or len(value) > column.type.length
            ):
                raise ValueError("Invalid field length or character")
            if isinstance(value, datetime) and value.utcoffset() is None:
                raise ValueError("Missing timestamp timezone")
        if not row.country.strip() or row.updated_at < row.created_at:
            raise ValueError("Invalid profile or timestamp order")
        expected[row.tenant_id] = row

    def read(query):
        return db.execute(query.with_for_update() if apply else query)

    require_owner_store(db, "customer_operations", Account.__table__, apply=apply)
    require_history_store(
        db, CustomerProfile.__table__, AuditLog.__table__, apply=apply
    )
    tenants = set(map(str, scope))
    inactive = read(
        select(organisations.c.tenant)
        .where(organisations.c.tenant.in_(tenants), organisations.c.active.is_(False))
        .order_by(organisations.c.tenant)
    )
    if set(inactive.scalars()) != tenants:
        raise ValueError("Inactive organisation required")
    accounts = read(
        select(Account.tenant_id)
        .where(Account.tenant_id.in_(scope.keys()))
        .order_by(Account.tenant_id)
    )
    if set(accounts.scalars()) != set(scope):
        raise ValueError("Missing product account dependency")

    def compare():
        query = (
            select(*(table.c[k] for k in columns))
            .where(
                or_(table.c.id.in_(scope.values()), table.c.tenant_id.in_(scope.keys()))
            )
            .order_by(table.c.tenant_id)
        )
        seen = set()
        for found in read(query):
            if found.tenant_id in seen or expected.get(found.tenant_id) != ProfileV1(
                *found
            ):
                raise ValueError("Existing profile or owner differs")
            seen.add(found.tenant_id)
        require_events(
            read,
            "profile.seed.v1",
            "customer_profile",
            scope,
            seen,
            operator=operator if apply else None,
        )
        return seen

    present = compare()
    missing = sorted(set(expected) - present)
    if apply and missing:
        with db.begin_nested():
            for key in missing:
                row = expected[key]
                db.execute(table.insert().values({k: getattr(row, k) for k in columns}))
                db.execute(
                    AuditLog.__table__.insert().values(
                        tenant_id=key,
                        actor_user_id=operator,
                        action="profile.seed.v1",
                        resource_type="customer_profile",
                        resource_id=str(row.id),
                    )
                )
            if compare() != set(scope):
                raise ValueError("Profile reconciliation failed")
    return dict(
        source=len(scope),
        matching=len(present),
        missing=len(missing),
        inserted=len(missing) if apply else 0,
    )
