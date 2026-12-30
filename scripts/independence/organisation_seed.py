"""Phase 71. Explicit, insert-only organisation staging. No startup or connection logic."""

from dataclasses import dataclass, field
from uuid import UUID
from sqlalchemy import inspect, select, text
from .source_contract import freeze_source, require_current_target
from ithute_shared.login.organisations import organisations
from ithute_shared.login.storage import deployment
from ithute_shared.security import record
from ithute_shared.security.storage import events, schema


@dataclass(frozen=True)
class Tenant:
    key: UUID
    name: str = field(repr=False)
    state: str


@dataclass(frozen=True)
class SeedV1:
    product: str
    rows: tuple[Tenant, ...] = field(repr=False)


def snapshot(source, product, selected):
    """From an approved isolated host snapshot. The caller supplies a product-specific allowlist."""
    keys = tuple(selected)
    if (
        not keys
        or not all(isinstance(k, UUID) for k in keys)
        or len(set(keys)) != len(keys)
    ):
        raise ValueError("Expected distinct tenant UUIDs")
    with source.connect() as db, db.begin():
        freeze_source(db)
        rows = tuple(
            Tenant(*row)
            for row in db.execute(
                text("""
            SELECT id,name,CASE
                WHEN status::text NOT IN ('active','suspended') OR status IS NULL THEN 'invalid'
                WHEN rejected_at IS NOT NULL THEN 'rejected'
                WHEN approved_at IS NULL THEN 'pending'
                ELSE status::text END
            FROM public.tenants WHERE id=ANY(CAST(:keys AS uuid[])) ORDER BY id
        """),
                {"keys": list(keys)},
            )
        )
    if len(rows) != len(keys) or {r.key for r in rows} != set(keys):
        raise ValueError("Incomplete tenant snapshot")
    return SeedV1(product, rows)


def stage(db, batch, *, apply=False):
    """Plan by default. Apply only inside a caller-owned transaction on the target."""
    require_current_target(db)
    if (
        type(apply) is not bool
        or not db.in_transaction()
        or not isinstance(batch, SeedV1)
        or not batch.rows
    ):
        raise ValueError("Expected explicit transaction and nonempty v1 batch")
    owner = select(deployment.c.product)
    if apply:
        owner = owner.with_for_update()
    if db.execute(owner).scalar_one() != batch.product:
        raise ValueError("Wrong target product")
    expected = {}
    states = {}
    for item in batch.rows:
        if (
            not isinstance(item.key, UUID)
            or str(item.key) in expected
            or item.state not in ("active", "suspended", "pending", "rejected")
            or not isinstance(item.name, str)
            or not item.name.strip()
            or len(item.name) > 150
            or item.name.strip() != item.name
            or not item.name.isprintable()
        ):
            raise ValueError("Invalid or duplicate source record")
        # Product membership and entitlement approval is a separate decision.
        expected[str(item.key)] = (item.name, False)
        states[item.state] = states.get(item.state, 0) + 1
    query = select(organisations).where(organisations.c.tenant.in_(expected.keys()))

    def read():
        return {r.tenant: (r.name, r.active) for r in db.execute(query)}

    if apply:
        query = query.with_for_update()
    existing = read()
    if any(expected[k] != v for k, v in existing.items()):
        raise ValueError("Existing organisation differs. Reconcile before proceeding")
    missing = expected.keys() - existing.keys()
    if apply and missing:
        audit = inspect(db).has_table(events.name, schema=schema(db))
        with db.begin_nested():
            for key in sorted(missing):
                db.execute(
                    organisations.insert().values(
                        tenant=key, name=expected[key][0], active=False
                    )
                )
                if audit:
                    record(db, key, "organisation.seeded", reference="v1")
            if read() != expected:
                raise ValueError("Target reconciliation failed")
    return {
        "source": len(expected),
        "states": states,
        "matching": len(existing),
        "missing": len(missing),
        "inserted": len(missing) if apply else 0,
    }
