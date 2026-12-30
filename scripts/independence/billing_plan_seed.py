"""Operator-only v1 import for hidden global legacy plans on an offline Billing target."""

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from uuid import UUID

from sqlalchemy import MetaData, func, inspect, or_, select, text

from ithute_billing.catalog import LEGACY_PLAN_CODES
from ithute_billing.models import BillingPlan
from ithute_shared.login.storage import deployment
from .source_contract import freeze_source, require_current_target

FIELDS = tuple("""
id code name currency monthly_price_minor annual_price_minor setup_fee_minor
included_mailboxes included_domains included_storage_mb max_api_keys
allow_metered_overages overage_mailbox_minor overage_domain_minor
overage_storage_gb_minor overage_api_key_minor overage_hosted_project_minor
overage_hosting_storage_gb_minor overage_database_minor
overage_database_storage_gb_minor overage_source_storage_gb_minor
included_hosted_projects hosting_storage_mb hosting_memory_mb_per_project
hosting_cpu_millicores_per_project hosting_pids_per_project
hosting_database_limit hosting_database_storage_mb hosting_source_storage_mb
product_category description website_pages includes_website_design
includes_logo_design includes_brand_guide includes_company_profile
includes_letterhead includes_page_headers_footers includes_business_templates
included_revisions content_updates_per_month support_level minimum_term_months
price_from customer_visible featured sort_order is_active lifecycle_state
retired_at created_at updated_at
""".split())
TARGET = BillingPlan.__table__
SOURCE = TARGET.to_metadata(MetaData(), schema="public")


@dataclass(frozen=True, repr=False)
class CatalogV1:
    rows: tuple[tuple, ...]

    def approval(self):
        """Bind a separately reviewed manifest to the complete ordered snapshot."""

        def encode(value):
            if isinstance(value, UUID):
                return str(value)
            if isinstance(value, datetime):
                return value.astimezone(timezone.utc).isoformat(timespec="microseconds")
            raise ValueError("Unexpected catalog field")

        self.validate()
        payload = json.dumps(
            ["billing/hidden-legacy/v1", FIELDS, self.rows],
            default=encode,
            separators=(",", ":"),
            allow_nan=False,
        )
        return sha256(payload.encode()).hexdigest()

    def validate(self):
        if not isinstance(self.rows, tuple) or not self.rows:
            raise ValueError("Empty or mutable manifest")
        pairs = []
        for row in self.rows:
            if not isinstance(row, tuple) or len(row) != len(FIELDS):
                raise ValueError("Unexpected plan shape")
            plan = dict(zip(FIELDS, row, strict=True))
            for key, value in plan.items():
                col = TARGET.c[key]
                if value is None and col.nullable:
                    continue
                if type(value) is not col.type.python_type:
                    raise ValueError("Invalid catalog field")
                if isinstance(value, datetime) and value.utcoffset() is None:
                    raise ValueError("Unzoned timestamp")
                if type(value) is int and key != "sort_order" and value < 0:
                    raise ValueError("Negative price or limit")
            if (
                plan["lifecycle_state"] != "legacy"
                or plan["customer_visible"]
                or plan["retired_at"] is not None
                or not plan["created_at"]
                or not plan["updated_at"]
                or plan["updated_at"] < plan["created_at"]
                or not plan["name"].strip()
                or not plan["minimum_term_months"]
                or not plan["currency"].isascii()
                or len(plan["currency"]) != 3
                or not plan["currency"].isalpha()
                or not plan["currency"].isupper()
            ):
                raise ValueError("Unsupported plan state")
            pairs.append((plan["id"], plan["code"]))
        if tuple(pairs) != selection(pairs):
            raise ValueError("Manifest order changed")


def selection(pairs):
    pairs = tuple(pairs)
    if not pairs or not all(
        isinstance(key, UUID) and key.int and code in LEGACY_PLAN_CODES
        for key, code in pairs
    ):
        raise ValueError("Expected approved legacy plan IDs and codes")
    if len({key for key, _ in pairs}) != len(pairs) or len(
        {code for _, code in pairs}
    ) != len(pairs):
        raise ValueError("Duplicate plan identifier or code")
    return tuple(sorted(pairs))


def require_plan_table(db, table):
    """Fail closed on hidden rows, write hooks or incomplete uniqueness guarantees."""
    # Pin the relation for the rest of this transaction before inspecting metadata.
    # Apply already holds a stronger lock. Both names come from module constants.
    if table is TARGET:
        db.execute(text("LOCK TABLE ONLY billing.billing_plans IN ACCESS SHARE MODE"))
    elif table is SOURCE:
        db.execute(text("LOCK TABLE ONLY public.billing_plans IN ACCESS SHARE MODE"))
    else:
        raise ValueError("Unexpected plan table")
    keys = db.execute(
        text("""
            SELECT a.attname, i.indisprimary
            FROM pg_catalog.pg_class c
            JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
            JOIN pg_catalog.pg_index i ON i.indrelid = c.oid
            JOIN pg_catalog.pg_attribute a ON a.attrelid = c.oid
                AND a.attnum = i.indkey[0]
            WHERE n.nspname = :schema AND c.relname = 'billing_plans'
                AND c.relkind = 'r' AND NOT c.relispartition
                AND NOT c.relrowsecurity AND NOT c.relhasrules
                AND NOT EXISTS (
                    SELECT 1 FROM pg_catalog.pg_inherits p
                    WHERE p.inhparent = c.oid OR p.inhrelid = c.oid
                )
                AND NOT EXISTS (
                    SELECT 1 FROM pg_catalog.pg_trigger t
                    WHERE t.tgrelid = c.oid AND NOT t.tgisinternal
                )
                AND i.indisvalid AND i.indisready AND i.indisunique
                AND i.indimmediate AND i.indnkeyatts = 1
                AND i.indpred IS NULL AND i.indexprs IS NULL
        """),
        {"schema": table.schema},
    )
    if not {("id", True), ("code", False)}.issubset(set(keys.tuples())):
        raise ValueError("Plan ownership or uniqueness requires review")


def read(db, table, pairs):
    require_plan_table(db, table)
    columns = inspect(db).get_columns(table.name, schema=table.schema)
    if (
        tuple(TARGET.c.keys()) != FIELDS
        or {c["name"] for c in columns} != set(FIELDS)
        or any(
            str(c["type"].compile(dialect=db.dialect))
            != str(TARGET.c[c["name"]].type.compile(dialect=db.dialect))
            or c["nullable"] != TARGET.c[c["name"]].nullable
            for c in columns
        )
    ):
        raise ValueError("Plan schema needs separate review")
    keys, codes = zip(*pairs, strict=True)
    stmt = (
        select(*(table.c[k] for k in FIELDS))
        .where(
            or_(
                table.c.id.in_(keys),
                func.lower(func.btrim(table.c.code, " \t\r\n\f\v")).in_(codes),
            )
        )
        .order_by(table.c.id)
    )
    return tuple(tuple(row) for row in db.execute(stmt))


def snapshot(source, approved):
    pairs = selection(approved)
    with source.connect() as db, db.begin():
        freeze_source(db)
        batch = CatalogV1(read(db, SOURCE, pairs))
    batch.validate()
    if tuple(row[:2] for row in batch.rows) != pairs:
        raise ValueError("Unmatched source IDs or codes")
    return batch


def stage(db, batch, approved_digest, *, apply=False):
    """Counts only by default. The caller owns the transaction and final rollback."""
    if type(apply) is not bool or not db.in_transaction():
        raise ValueError("Explicit transaction and boolean apply flag required")
    if (
        type(batch) is not CatalogV1
        or type(approved_digest) is not str
        or batch.approval() != approved_digest
    ):
        raise ValueError("Manifest changed since approval")
    require_current_target(db)
    pairs = tuple(row[:2] for row in batch.rows)
    with db.begin_nested():
        if list(db.scalars(select(deployment.c.product).with_for_update())) != [
            "billing"
        ]:
            raise ValueError("Expected the dedicated Billing deployment")
        if apply:
            db.execute(
                text("LOCK TABLE billing.billing_plans IN SHARE ROW EXCLUSIVE MODE")
            )
        current = read(db, TARGET, pairs)
        if any(row not in batch.rows for row in current):
            raise ValueError("Existing plan ID, code or terms conflict")
        missing = [
            dict(zip(FIELDS, row, strict=True))
            for row in batch.rows
            if row not in current
        ]
        if apply and missing:
            db.execute(TARGET.insert(), missing)
        if apply and read(db, TARGET, pairs) != batch.rows:
            raise ValueError("Plan reconciliation failed")
        return {
            "matched": len(current),
            "missing": len(missing),
            "inserted": len(missing) if apply else 0,
        }
