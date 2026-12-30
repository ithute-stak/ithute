"""Offline insert-only rehearsal for one closed manual legacy subscription."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import inspect, select, text

from ithute_billing.models import TenantSubscription, SubscriptionStatus
from ithute_shared.login.organisations import organisations
from .target_contract import require_product_store
from . import billing_plan_seed as plans
from .source_contract import freeze_source, require_current_target, require_keys

TARGET = TenantSubscription.__table__
COLUMNS = tuple("""
id tenant_id plan_id base_plan_id pending_plan_id pending_plan_effective_at
status current_period_start current_period_end cancel_at_period_end provider
provider_customer_id provider_subscription_id past_due_since grace_ends_at created_at updated_at
""".split())


@dataclass(frozen=True, repr=False)
class ClosedV1:
    subscription: UUID
    tenant: UUID
    organisation: str
    plan: UUID
    code: str
    plan_digest: str
    start: datetime
    end: datetime
    created: datetime
    updated: datetime
    captured: datetime

    def values(self):
        if (
            any(
                type(k) is not UUID or not k.int
                for k in (self.subscription, self.tenant, self.plan)
            )
            or type(self.organisation) is not str
            or not self.organisation.isprintable()
            or self.organisation.strip() != self.organisation
            or not 1 <= len(self.organisation) <= 150
            or type(self.code) is not str
            or self.code not in plans.LEGACY_PLAN_CODES
            or type(self.plan_digest) is not str
            or any(
                type(t) is not datetime or t.utcoffset() is None
                for t in (
                    self.start,
                    self.end,
                    self.created,
                    self.updated,
                    self.captured,
                )
            )
            or not self.created <= self.start < self.end <= self.captured
            or not self.start <= self.updated <= self.captured
        ):
            raise ValueError("Invalid closed subscription evidence")
        return dict(
            id=self.subscription,
            tenant_id=self.tenant,
            plan_id=self.plan,
            base_plan_id=None,
            pending_plan_id=None,
            pending_plan_effective_at=None,
            status=SubscriptionStatus.canceled,
            current_period_start=self.start,
            current_period_end=self.end,
            cancel_at_period_end=False,
            provider="manual",
            provider_customer_id=None,
            provider_subscription_id=None,
            past_due_since=None,
            grace_ends_at=None,
            created_at=self.created,
            updated_at=self.updated,
        )


def require_subscription_shape(db, *, origin):
    """Lock the complete read set and verify the host or standalone subscription contract."""
    schema = "public" if origin else "billing"
    if origin:
        db.execute(
            text(
                """LOCK TABLE ONLY public.tenants, ONLY public.tenant_subscriptions,
                    ONLY public.billing_invoices, ONLY public.billing_payment_events,
                    ONLY public.usage_snapshots, ONLY public.billing_plans IN ACCESS SHARE MODE NOWAIT"""
            )
        )
    else:
        require_product_store(db, "billing", organisations, apply=True)
        db.execute(
            text(
                """LOCK TABLE ONLY billing.billing_plans, ONLY billing.tenant_subscriptions,
                    ONLY billing.billing_invoices, ONLY billing.billing_payment_events,
                    ONLY billing.usage_snapshots IN SHARE ROW EXCLUSIVE MODE"""
            )
        )
    # Never infer absence from a policy-filtered table. Guard all relations
    # used for provider, ledger and parent checks, including empty ones.
    tables = [
        schema + "." + name
        for name in (
            "tenant_subscriptions",
            "usage_snapshots",
            "billing_invoices",
            "billing_payment_events",
            "billing_plans",
        )
    ]
    if origin:
        tables.append("public.tenants")
    visible = db.scalar(
        text("""
        SELECT count(*) FROM pg_catalog.pg_class c
        WHERE c.oid=ANY(CAST(:names AS regclass[])) AND c.relkind='r'
          AND NOT c.relispartition AND NOT c.relrowsecurity AND NOT c.relhasrules
          AND NOT EXISTS (SELECT FROM pg_catalog.pg_inherits WHERE inhparent=c.oid OR inhrelid=c.oid)
          AND NOT EXISTS (SELECT FROM pg_catalog.pg_trigger WHERE tgrelid=c.oid AND NOT tgisinternal)
    """),
        {"names": tables},
    )
    if visible != len(tables):
        raise ValueError("Incomplete Billing snapshot")
    catalog = inspect(db)
    columns = catalog.get_columns(TARGET.name, schema=schema)
    # The host enum belongs to public and the standalone enum to billing.
    # Verify actual enum identity and labels, not search-path-dependent spelling.
    labels = list(
        db.scalars(
            text("""
        SELECT e.enumlabel FROM pg_catalog.pg_attribute a
        JOIN pg_catalog.pg_type t ON t.oid=a.atttypid
        JOIN pg_catalog.pg_enum e ON e.enumtypid=t.oid
        WHERE a.attrelid=CAST(:name AS regclass) AND a.attname='status'
          AND t.typnamespace=CAST(:schema AS regnamespace) AND t.typname='subscriptionstatus'
        ORDER BY e.enumsortorder
    """),
            {"name": schema + ".tenant_subscriptions", "schema": schema},
        )
    )
    if labels != [status.name for status in SubscriptionStatus]:
        raise ValueError("Unexpected subscription states")
    if (
        tuple(TARGET.c.keys()) != COLUMNS
        or {c["name"] for c in columns} != set(COLUMNS)
        or any(
            c["nullable"] != TARGET.c[c["name"]].nullable
            or c.get("identity")
            or c.get("computed")
            or (
                c["name"] != "status"
                and c["type"].compile(dialect=db.dialect)
                != TARGET.c[c["name"]].type.compile(dialect=db.dialect)
            )
            for c in columns
        )
    ):
        raise ValueError("Subscription schema requires review")
    # Unknown edges can hide new dependencies outside the reviewed set.
    edges = db.execute(
        text("""
        SELECT child.relname, src.attname, parent.relname, dst.attname,
               fk.confdeltype, fk.confupdtype, fk.convalidated AND NOT fk.condeferrable
               AND cardinality(fk.conkey)=1 AND child.relnamespace=parent.relnamespace
        FROM pg_catalog.pg_constraint fk
        JOIN pg_catalog.pg_class child ON child.oid=fk.conrelid
        JOIN pg_catalog.pg_class parent ON parent.oid=fk.confrelid
        JOIN pg_catalog.pg_attribute src ON src.attrelid=child.oid AND src.attnum=fk.conkey[1]
        JOIN pg_catalog.pg_attribute dst ON dst.attrelid=parent.oid AND dst.attnum=fk.confkey[1]
        WHERE fk.contype='f' AND CAST(:relation AS regclass) IN (fk.conrelid,fk.confrelid)
    """),
        {"relation": schema + ".tenant_subscriptions"},
    )
    expected = [
        ("tenant_subscriptions", "plan_id", "billing_plans", "id", "a", "a", True),
        ("tenant_subscriptions", "base_plan_id", "billing_plans", "id", "r", "a", True),
        (
            "tenant_subscriptions",
            "pending_plan_id",
            "billing_plans",
            "id",
            "r",
            "a",
            True,
        ),
        (
            "billing_invoices",
            "subscription_id",
            "tenant_subscriptions",
            "id",
            "n",
            "a",
            True,
        ),
    ]
    if origin:
        expected.append(
            ("tenant_subscriptions", "tenant_id", "tenants", "id", "c", "a", True)
        )
    if sorted(edges) != sorted(expected):
        raise ValueError("Unexpected subscription dependencies")
    if origin:
        require_keys(
            db,
            {
                "tenants",
                "tenant_subscriptions",
                "billing_plans",
                "billing_invoices",
                "billing_payment_events",
                "usage_snapshots",
            },
            {("tenant_subscriptions", ("tenant_id",))},
            {
                ("tenant_subscriptions", "tenant_id", "tenants"),
                ("tenant_subscriptions", "plan_id", "billing_plans"),
                ("tenant_subscriptions", "base_plan_id", "billing_plans"),
                ("tenant_subscriptions", "pending_plan_id", "billing_plans"),
                ("billing_invoices", "subscription_id", "tenant_subscriptions"),
            },
        )
    else:
        keys = db.execute(text("""
            SELECT a.attname, i.indisprimary FROM pg_catalog.pg_index i
            JOIN pg_catalog.pg_attribute a ON a.attrelid=i.indrelid AND a.attnum=i.indkey[0]
            WHERE i.indrelid='billing.tenant_subscriptions'::regclass AND i.indisunique
              AND i.indisvalid AND i.indisready AND i.indimmediate AND i.indnkeyatts=1
              AND i.indpred IS NULL AND i.indexprs IS NULL
        """))
        if not {("id", True), ("tenant_id", False)} <= set(keys):
            raise ValueError("Missing subscription identity")


def _check_dependencies(db, approved, *, origin, unchanged_since_creation=False):
    require_subscription_shape(db, origin=origin)
    schema = "public" if origin else "billing"
    ids = dict(tenant=approved.tenant, sub=approved.subscription)
    if origin:
        parents = db.execute(
            text("""
            SELECT name FROM public.tenants WHERE id=:tenant AND status::text IN ('active','suspended')
              AND approved_at IS NOT NULL AND approved_at<=:created AND rejected_at IS NULL
        """),
            dict(tenant=approved.tenant, created=approved.created),
        ).all()
        if parents != [(approved.organisation,)]:
            raise ValueError("Unmatched source tenant")
    else:
        if db.execute(
            select(organisations.c.name, organisations.c.active).where(
                organisations.c.tenant == str(approved.tenant)
            )
        ).all() != [(approved.organisation, False)]:
            raise ValueError("Expected an inactive matching organisation")
    # Schema names are constants, never user input. Do not read event payloads or provider IDs.
    if db.scalar(
        text(f"""
        SELECT EXISTS(SELECT FROM {schema}.billing_invoices WHERE tenant_id=:tenant OR tenant_id IS NULL OR subscription_id=:sub)
            OR EXISTS(SELECT FROM {schema}.billing_payment_events WHERE tenant_id=:tenant OR tenant_id IS NULL)
            OR EXISTS(SELECT FROM {schema}.usage_snapshots WHERE tenant_id IS NULL)
    """),
        ids,
    ):
        raise ValueError("Dependent Billing history requires separate review")
    table = plans.SOURCE if origin else plans.TARGET
    batch = plans.CatalogV1(plans.read(db, table, ((approved.plan, approved.code),)))
    batch.validate()
    if (
        len(batch.rows) != 1
        or batch.rows[0][:2] != (approved.plan, approved.code)
        or batch.rows[0][plans.FIELDS.index("created_at")] > approved.start
        or batch.rows[0][plans.FIELDS.index("updated_at")] > approved.captured
        or (
            unchanged_since_creation
            and not (
                batch.rows[0][plans.FIELDS.index("created_at")]
                <= batch.rows[0][plans.FIELDS.index("updated_at")]
                <= approved.created
            )
        )
        or batch.approval() != approved.plan_digest
    ):
        raise ValueError("Plan differs from approval")


def _check(db, approved, *, origin):
    _check_dependencies(db, approved, origin=origin)
    schema = "public" if origin else "billing"
    if db.scalar(
        text(
            f"SELECT EXISTS(SELECT FROM {schema}.usage_snapshots WHERE tenant_id=:tenant)"
        ),
        dict(tenant=approved.tenant),
    ):
        raise ValueError("Dependent Billing history requires separate review")


def _present(db, expected, *, origin):
    schema = "public" if origin else "billing"
    # Null-only fields are checked in SQL, never projected outside the store.
    fields = [key for key, value in expected.items() if value is not None]
    empty = " AND ".join(key + " IS NULL" for key in COLUMNS if expected[key] is None)
    rows = db.execute(
        text(f"""
        SELECT {','.join(fields)}, ({empty}) AS no_links
        FROM {schema}.tenant_subscriptions WHERE id=:sub OR tenant_id=:tenant LIMIT 2
    """),
        dict(sub=expected["id"], tenant=expected["tenant_id"]),
    ).all()
    if not rows and not origin:
        return False
    if rows != [tuple(expected[k] for k in fields) + (True,)]:
        raise ValueError("Missing or conflicting subscription history")
    return True


def stage(db, source, approved, *, apply=False):
    """Never commit, update a subscription, invoke providers or grant service."""
    if (
        type(approved) is not ClosedV1
        or type(apply) is not bool
        or not db.in_transaction()
        or db.dialect.name != "postgresql"
        or source.dialect.name != "postgresql"
        or not source.hide_parameters
        or not db.engine.hide_parameters
    ):
        raise ValueError("Private snapshots and explicit transaction required")
    require_current_target(db)
    expected = approved.values()
    with source.connect() as src, src.begin(), db.begin_nested():
        freeze_source(src)
        if src.scalar(text("SELECT current_database()")) == db.scalar(
            text("SELECT current_database()")
        ):
            raise ValueError("Separate snapshots required")
        timeout = db.scalar(text("SHOW lock_timeout"))
        db.execute(text("SET LOCAL lock_timeout='5s'"))
        _check(src, approved, origin=True)
        _present(src, expected, origin=True)
        _check(db, approved, origin=False)
        matched = _present(db, expected, origin=False)
        if apply and not matched:
            db.execute(TARGET.insert().values(**expected))
            if not _present(db, expected, origin=False):
                raise ValueError("Subscription not reconciled")
        db.execute(
            text("SELECT set_config('lock_timeout', :old, true)"), dict(old=timeout)
        )
        return dict(matched=int(matched), inserted=int(apply and not matched), source=1)
