"""Offline delivery-only v1 rehearsal for a frozen Business Documents extract."""

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from uuid import UUID

from sqlalchemy import inspect, select, text

from ithute_business_documents.storage import Base, Owner, tables
from ithute_document_engine.documents import Document, KINDS
from ithute_shared.login.organisations import organisations
from ithute_shared.login.storage import accounts
from .target_contract import require_product_store

from .source_contract import freeze_source, require_current_target

archive, series, _, activity, _ = tables
history = (series, archive, activity)


@dataclass(frozen=True, repr=False)
class DeliveryV1:
    tenant: UUID
    company: str
    subject: str
    mailbox: UUID
    address: str
    year: int
    counter: int
    # Independently approved (document ID, event ID, sequence number) triples.
    notes: tuple[tuple[UUID, UUID, int], ...]
    fingerprint: str

    def validate(self):
        if (
            any(type(v) is not UUID or not v.int for v in (self.tenant, self.mailbox))
            or any(
                type(v) is not str or not v or v.strip() != v
                for v in (self.company, self.subject, self.address)
            )
            or type(self.year) is not int
            or not 1000 <= self.year <= 9999
            or type(self.counter) is not int
            or not 1 <= self.counter < 999999
            or type(self.fingerprint) is not str
            or not re.fullmatch("[0-9a-f]{64}", self.fingerprint)
            or type(self.notes) is not tuple
            or not 1 <= len(self.notes) <= 100
        ):
            raise ValueError("Invalid delivery approval")
        for row in self.notes:
            if (
                type(row) is not tuple
                or len(row) != 3
                or any(type(v) is not UUID or not v.int for v in row[:2])
                or type(row[2]) is not int
                or not 1 <= row[2] <= self.counter
            ):
                raise ValueError("Invalid delivery dependency")
        if any(len(set(col)) != len(self.notes) for col in zip(*self.notes)):
            raise ValueError("Duplicate document, activity or number")


def fingerprint(rows):
    """Canonical v1 digest over ordered, encrypted rows including timestamps."""

    def encode(value):
        if isinstance(value, datetime):
            return value.astimezone(timezone.utc).isoformat()
        if isinstance(value, UUID):
            return str(value)
        raise ValueError("Unsupported archive value")

    return sha256(
        json.dumps(rows, default=encode, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _check_store(db, manifest, status, *, writing=False):
    mode = "SHARE ROW EXCLUSIVE" if writing else "ACCESS SHARE"
    db.execute(text("SET LOCAL lock_timeout = '5s'"))
    expected = {t.name: t for t in Base.metadata.tables.values()}
    names = ", ".join("ONLY " + expected[name].fullname for name in sorted(expected))
    db.execute(text(f"LOCK TABLE {names} IN {mode} MODE"))
    actual = db.execute(text("""
        SELECT relname, relkind='r' AND NOT relispartition AND NOT relhassubclass
            AND NOT relrowsecurity AND NOT relhasrules
            AND NOT EXISTS (SELECT FROM pg_inherits WHERE inhrelid=c.oid)
            AND NOT EXISTS (SELECT FROM pg_trigger WHERE tgrelid=c.oid AND NOT tgisinternal)
        FROM pg_catalog.pg_class c
        WHERE relnamespace='business_documents'::regnamespace
          AND relkind IN ('r','p','v','m','f')
    """)).all()
    if set(actual) != {(name, True) for name in expected}:
        raise ValueError("Unexpected or filtered document store")
    # Also inspect dependencies of the empty related tables and incoming
    # references from outside the archive. Never attach unrelated history.
    links = db.execute(
        text("""
        SELECT cn.nspname || '.' || child.relname, pn.nspname || '.' || parent.relname,
               fk.attname, pk.attname, f.confdeltype,
               f.convalidated AND NOT f.condeferrable AND f.confupdtype='a'
                 AND f.confmatchtype='s' AND cardinality(f.conkey)=1
        FROM pg_catalog.pg_constraint f
        JOIN pg_catalog.pg_class child ON child.oid=f.conrelid
        JOIN pg_catalog.pg_namespace cn ON cn.oid=child.relnamespace
        JOIN pg_catalog.pg_class parent ON parent.oid=f.confrelid
        JOIN pg_catalog.pg_namespace pn ON pn.oid=parent.relnamespace
        JOIN pg_catalog.pg_attribute fk ON fk.attrelid=child.oid AND fk.attnum=f.conkey[1]
        JOIN pg_catalog.pg_attribute pk ON pk.attrelid=parent.oid AND pk.attnum=f.confkey[1]
        WHERE f.contype='f' AND (child.relnamespace='business_documents'::regnamespace
                             OR parent.relnamespace='business_documents'::regnamespace)
    """)
    )
    delete_modes = {None: "a", "RESTRICT": "r", "CASCADE": "c"}
    declared = [
        (
            table.fullname,
            fk.referred_table.fullname,
            element.parent.name,
            element.column.name,
            delete_modes[fk.ondelete],
            True,
        )
        for table in expected.values()
        for fk in table.foreign_key_constraints
        for element in fk.elements
    ]
    if sorted(tuple(link) for link in links) != sorted(declared):
        raise ValueError("Missing or unexpected document dependency")
    catalog = inspect(db)
    unique = {
        tuple(c["column_names"])
        for c in catalog.get_unique_constraints(
            "mailboxes", schema="business_documents"
        )
    }
    if not {("tenant_id", "subject"), ("address",)} <= unique:
        raise ValueError("Issuer identity is not unique")
    for name, table in expected.items():
        columns = catalog.get_columns(name, schema=table.schema)
        key = catalog.get_pk_constraint(name, schema=table.schema)
        if key["constrained_columns"] != list(table.primary_key.columns.keys()) or [
            (c["name"], str(c["type"].compile(db.dialect)), c["nullable"])
            for c in columns
        ] != [(c.name, str(c.type.compile(db.dialect)), c.nullable) for c in table.c]:
            raise ValueError("Unexpected document schema")
        if table not in history and table is not Owner.__table__:
            if db.execute(select(1).select_from(table).limit(1)).first():
                raise ValueError("Related document history requires separate mapping")
    if db.execute(
        select(
            Owner.id, Owner.tenant_id, Owner.subject, Owner.address, Owner.status
        ).limit(2)
    ).all() != [
        (manifest.mailbox, manifest.tenant, manifest.subject, manifest.address, status)
    ]:
        raise ValueError("Unapproved document directory")


def _read(db, count):
    return [
        [
            dict(r)
            for r in db.execute(
                select(table).order_by(*table.primary_key.columns).limit(limit + 1)
            ).mappings()
        ]
        for table, limit in zip(history, (1, count, count))
    ]


def _verify(rows, approved, decrypt):
    counters, documents, events = rows
    prefix = f"{KINDS['delivery'][1]}-{approved.year}"
    if (
        len(documents) != len(approved.notes)
        or len(events) != len(approved.notes)
        or counters
        != [dict(mailbox_id=approved.mailbox, series=prefix, number=approved.counter)]
        or fingerprint(rows) != approved.fingerprint
    ):
        raise ValueError("Unreconciled delivery history")
    docs = {row["id"]: row for row in documents}
    actions = {row["id"]: row for row in events}

    def reopen(ciphertext):
        value = decrypt(ciphertext)
        if type(value) is not str or value == ciphertext:
            raise ValueError
        return value

    try:
        for key, event_id, sequence in approved.notes:
            row = docs[key]
            event = actions[event_id]
            payload = reopen(row["payload"])
            doc = Document.model_validate_json(payload)
            expected = dict(
                action="Saved document",
                document=str(key),
                revision=1,
                actor=str(approved.mailbox),
            )
            if (
                row["mailbox_id"] != approved.mailbox
                or event["mailbox_id"] != approved.mailbox
                or row["revision"] != 1
                or row["category"] != "document"
                or event["recorded"] < row["updated"]
                or doc.model_dump_json() != payload
                or doc.kind != "delivery"
                or doc.company != approved.company
                or doc.issued.year != approved.year
                or doc.reference != f"{prefix}-{sequence:06d}"
                or doc.customer_id
                or doc.employee_id
                or doc.logo
                or doc.letterhead
                or doc.print_details
                or reopen(row["caption"])
                != f"{KINDS['delivery'][0]} {doc.reference} · {doc.party}"
                or reopen(event["event"]) != json.dumps(expected)
            ):
                raise ValueError
    except Exception:
        raise ValueError("Delivery or ownership evidence requires review") from None


def stage(db, source, approved, decrypt, *, apply=False):
    """Never create or activate an issuer. The caller owns the target transaction."""
    if (
        type(approved) is not DeliveryV1
        or type(apply) is not bool
        or not callable(decrypt)
        or not db.in_transaction()
        or db.dialect.name != "postgresql"
        or source.dialect.name != "postgresql"
        or not source.hide_parameters
        or not db.engine.hide_parameters
    ):
        raise ValueError("Expected protected rehearsal connections and v1 approval")
    require_current_target(db)
    approved.validate()
    count = len(approved.notes)
    with source.begin() as origin:
        freeze_source(origin)
        if origin.scalar(text("SELECT current_database()")) == db.scalar(
            text("SELECT current_database()")
        ):
            raise ValueError("Separate database required")
        if origin.scalar(text("""
            SELECT EXISTS (
                SELECT FROM pg_catalog.pg_class c
                JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
                WHERE n.nspname NOT IN ('business_documents', 'information_schema')
                  AND n.nspname !~ '^pg_' AND c.relkind IN ('r','p','v','m','f')
            )
        """)):
            raise ValueError("Use only a dedicated delivery extract")
        _check_store(origin, approved, "active")
        rows = _read(origin, count)
        _verify(rows, approved, decrypt)

    def check(query, expected):
        if db.execute(query.with_for_update() if apply else query).all() != [expected]:
            raise ValueError("Inactive product, tenant and subject mapping required")

    with db.begin_nested():
        timeout = db.scalar(text("SHOW lock_timeout"))
        require_product_store(
            db, "business_documents", organisations, accounts, apply=apply
        )
        _check_store(db, approved, "inactive", writing=apply)
        tenant = str(approved.tenant)
        check(
            select(organisations.c.name, organisations.c.active).where(
                organisations.c.tenant == tenant
            ),
            (approved.company, False),
        )
        check(
            select(accounts.c.active, accounts.c.permissions).where(
                accounts.c.tenant == tenant, accounts.c.subject == approved.subject
            ),
            (False, []),
        )
        existing = _read(db, count)
        if any(existing) and existing != rows:
            raise ValueError("Conflicting or incomplete delivery target")
        inserted = apply and not any(existing)
        if inserted:
            for table, records in zip(history, rows):
                db.execute(table.insert(), records)
            if _read(db, count) != rows:
                raise ValueError("Delivery reconciliation failed")
        db.execute(
            text("SELECT set_config('lock_timeout', :value, true)"), {"value": timeout}
        )
    return dict(
        source=count,
        matched=count if any(existing) else 0,
        inserted=count if inserted else 0,
    )
