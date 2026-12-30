"""Offline, insert-only v1 history for unbilled usage of a suspended tenant."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import inspect, select, text

from ithute_billing.models import UsageSnapshot
from ithute_billing.usage import Usage
from ithute_shared.login.organisations import organisations
from ithute_shared.login.storage import deployment
from .source_contract import require_keys

TABLE = UsageSnapshot.__table__
COLUMNS = tuple("""
id tenant_id mailboxes domains storage_bytes api_keys hosted_projects
hosting_storage_bytes hosting_database_count hosting_database_storage_bytes
hosting_source_storage_bytes period_start period_end captured_at
""".split())


@dataclass(frozen=True, repr=False)
class PeriodV1:
    id: UUID
    usage: Usage
    start: datetime
    end: datetime
    captured: datetime


@dataclass(frozen=True, repr=False)
class HistoryV1:
    tenant: UUID
    name: str
    cutoff: datetime
    periods: tuple[PeriodV1, ...]

    def rows(self):
        if (
            type(self.tenant) is not UUID
            or not self.tenant.int
            or type(self.name) is not str
            or not self.name.isprintable()
            or not 1 <= len(self.name) <= 150
            or self.name.strip() != self.name
            or type(self.cutoff) is not datetime
            or self.cutoff.utcoffset() is None
            or type(self.periods) is not tuple
            or not self.periods
        ):
            raise ValueError("Immutable reviewed usage history required")
        result = {}
        previous = None
        for part in self.periods:
            if (
                type(part) is not PeriodV1
                or type(part.id) is not UUID
                or not part.id.int
                or part.id in result
                or type(part.usage) is not Usage
                or type(part.usage.tenant) is not UUID
                or part.usage.tenant != self.tenant
                or any(
                    type(t) is not datetime or t.utcoffset() is None
                    for t in (part.start, part.end, part.captured)
                )
                or not part.start < part.end <= part.captured <= self.cutoff
                or (
                    previous is not None
                    and (
                        part.start != previous.end or part.captured <= previous.captured
                    )
                )
            ):
                raise ValueError("Unverified or noncontiguous usage period")
            values = part.usage.metrics()
            values["storage_bytes"] = values.pop("allocated_storage_bytes")
            if any(
                v >= (1 << (63 if k.endswith("_bytes") else 31))
                for k, v in values.items()
            ):
                raise ValueError("Usage exceeds storage range")
            result[part.id] = dict(
                id=part.id,
                tenant_id=self.tenant,
                period_start=part.start,
                period_end=part.end,
                captured_at=part.captured,
                **values,
            )
            previous = part
        return result


def _check_store(db, batch, source):
    schema = "public" if source else "billing"
    tables = {
        "usage_snapshots",
        "billing_invoices",
        "billing_payment_events",
        "tenant_subscriptions",
    }
    parents = (
        ["public.tenants"]
        if source
        else ["product_login.deployment", "product_login.organisations"]
    )
    names = sorted([schema + "." + t for t in tables] + parents)
    mode = "ACCESS SHARE" if source else "SHARE ROW EXCLUSIVE"
    # All identifiers are constant. Never inspect financial or provider payloads.
    original = db.scalar(text("SHOW lock_timeout"))
    db.execute(text("SET LOCAL lock_timeout = '5s'"))
    db.execute(
        text(
            "LOCK TABLE "
            + ", ".join("ONLY " + t for t in names)
            + " IN "
            + mode
            + " MODE"
        )
    )
    db.execute(text("SELECT set_config('lock_timeout',:old,true)"), dict(old=original))
    if (
        db.scalar(
            text("""
        SELECT count(*) FROM pg_catalog.pg_class c
        WHERE c.oid=ANY(CAST(:names AS regclass[])) AND c.relkind='r'
          AND NOT c.relispartition AND NOT c.relrowsecurity AND NOT c.relhasrules
          AND NOT EXISTS (SELECT FROM pg_catalog.pg_inherits WHERE inhparent=c.oid OR inhrelid=c.oid)
          AND NOT EXISTS (SELECT FROM pg_catalog.pg_trigger WHERE tgrelid=c.oid AND NOT tgisinternal)
    """),
            dict(names=names),
        )
        != len(names)
    ):
        raise ValueError("Incomplete usage dependency coverage")
    columns = inspect(db).get_columns(TABLE.name, schema=schema)
    if (
        tuple(TABLE.c.keys()) != COLUMNS
        or {c["name"] for c in columns} != set(COLUMNS)
        or any(
            c["nullable"] != TABLE.c[c["name"]].nullable
            or c.get("identity")
            or c.get("computed")
            or c["type"].compile(dialect=db.dialect)
            != TABLE.c[c["name"]].type.compile(dialect=db.dialect)
            for c in columns
        )
    ):
        raise ValueError("Unexpected usage projection")
    pk = db.scalar(
        text("""
        SELECT count(*) FROM pg_catalog.pg_index i
        JOIN pg_catalog.pg_attribute a ON a.attrelid=i.indrelid AND a.attnum=i.indkey[0]
        WHERE i.indrelid=CAST(:table AS regclass) AND i.indisprimary AND i.indisvalid
        AND i.indisready AND i.indimmediate AND i.indnkeyatts=1 AND a.attname='id'
    """),
        dict(table=schema + ".usage_snapshots"),
    )
    links = db.execute(
        text("""
        SELECT child.relname,src.attname,parent.relname,dst.attname,f.confdeltype,
          f.convalidated AND NOT f.condeferrable AND cardinality(f.conkey)=1
          AND child.relnamespace=parent.relnamespace AND f.confupdtype='a'
        FROM pg_catalog.pg_constraint f
        JOIN pg_catalog.pg_class child ON f.conrelid=child.oid
        JOIN pg_catalog.pg_class parent ON f.confrelid=parent.oid
        JOIN pg_catalog.pg_attribute src ON src.attrelid=child.oid AND src.attnum=f.conkey[1]
        JOIN pg_catalog.pg_attribute dst ON dst.attrelid=parent.oid AND dst.attnum=f.confkey[1]
        WHERE f.contype='f' AND CAST(:table AS regclass) IN (f.conrelid,f.confrelid)
    """),
        dict(table=schema + ".usage_snapshots"),
    )
    expected = [
        ("billing_invoices", "usage_snapshot_id", "usage_snapshots", "id", "n", True)
    ]
    if source:
        expected.append(("usage_snapshots", "tenant_id", "tenants", "id", "c", True))
    if pk != 1 or sorted(tuple(r) for r in links) != sorted(expected):
        raise ValueError("Unreviewed usage dependency")
    if source:
        require_keys(
            db,
            tables | {"tenants"},
            set(),
            {
                ("usage_snapshots", "tenant_id", "tenants"),
                ("billing_invoices", "usage_snapshot_id", "usage_snapshots"),
            },
        )
        parent = db.execute(
            text("""
            SELECT name FROM public.tenants WHERE id=:tenant AND status::text='suspended'
              AND approved_at <= :first AND rejected_at IS NULL
        """),
            dict(tenant=batch.tenant, first=batch.periods[0].start),
        ).all()
        if parent != [(batch.name,)]:
            raise ValueError("Unverified usage owner")
    else:
        if list(db.scalars(select(deployment.c.product))) != ["billing"] or db.execute(
            select(organisations.c.name, organisations.c.active).where(
                organisations.c.tenant == str(batch.tenant)
            )
        ).all() != [(batch.name, False)]:
            raise ValueError("Inactive matching Billing organisation required")
    if db.scalar(
        text(f"""
        SELECT EXISTS(SELECT FROM {schema}.billing_invoices WHERE tenant_id=:tenant OR tenant_id IS NULL
                      OR usage_snapshot_id=ANY(CAST(:ids AS uuid[])))
        OR EXISTS(SELECT FROM {schema}.billing_payment_events WHERE tenant_id=:tenant OR tenant_id IS NULL)
        OR EXISTS(SELECT FROM {schema}.tenant_subscriptions WHERE tenant_id=:tenant OR tenant_id IS NULL)
    """),
        dict(tenant=batch.tenant, ids=[part.id for part in batch.periods]),
    ):
        raise ValueError("Financial history requires separate review")


def _match(db, batch, rows, *, source):
    schema = "public" if source else "billing"
    remaining = dict(rows)
    with db.execute(
        text(f"""
        SELECT {','.join(COLUMNS)} FROM {schema}.usage_snapshots
        WHERE tenant_id=:tenant OR id=ANY(CAST(:ids AS uuid[]))
    """).execution_options(yield_per=128),
        dict(tenant=batch.tenant, ids=list(rows)),
    ) as result:
        for row in result.mappings():
            if remaining.pop(row.id, None) != dict(row):
                raise ValueError("Unexpected or conflicting usage")
    if remaining and (source or len(remaining) != len(rows)):
        raise ValueError("Partial usage history")
    return not remaining


def stage(db, source, batch, *, apply=False):
    """Never bill, create a grant, overwrite history or commit the caller's work."""
    if (
        type(batch) is not HistoryV1
        or type(apply) is not bool
        or not db.in_transaction()
        or db.dialect.name != "postgresql"
        or source.dialect.name != "postgresql"
        or not db.engine.hide_parameters
        or not source.hide_parameters
        or getattr(db.connection.driver_connection, "autocommit", None) is not False
    ):
        raise ValueError("Private snapshots and caller transaction required")
    # The ownership query must see commits made before the target locks were won.
    if db.scalar(text("SHOW transaction_isolation")) != "read committed":
        raise ValueError("Current target visibility required after locking")
    rows = batch.rows()
    with source.connect() as src, src.begin(), db.begin_nested():
        src.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        if not src.scalar(text("""
            SELECT current_setting('transaction_read_only')='on'
                AND current_setting('transaction_isolation')='repeatable read'
        """)):
            raise ValueError("Source must be a frozen read-only snapshot")
        if src.scalar(text("SELECT current_database()")) == db.scalar(
            text("SELECT current_database()")
        ):
            raise ValueError("Distinct frozen snapshots required")
        _check_store(src, batch, True)
        _match(src, batch, rows, source=True)
        _check_store(db, batch, False)
        existing = _match(db, batch, rows, source=False)
        if apply and not existing:
            db.execute(TABLE.insert(), list(rows.values()))
            if not _match(db, batch, rows, source=False):
                raise ValueError("Usage reconciliation failed")
        return dict(
            source=len(rows),
            matched=len(rows) if existing else 0,
            inserted=len(rows) if apply and not existing else 0,
        )
