"""Offline delivery-only rehearsal for a frozen Business Documents extract."""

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
from .target_contract import _require_tables, require_product_store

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
        self._bindings()

    def _bindings(self):
        if (
            type(self.notes) is not tuple
            or not 1 <= len(self.notes) <= 100
            or any(type(row) is not tuple or len(row) != 3 for row in self.notes)
        ):
            raise ValueError("Invalid delivery dependencies")
        return _validate(
            self,
            ((self.year, self.counter),),
            tuple(
                (key, event, self.year, sequence) for key, event, sequence in self.notes
            ),
        )


@dataclass(frozen=True, repr=False)
class DeliveryYearsV2:
    """One independently reviewed issuer, including years with only reservations."""

    tenant: UUID
    company: str
    subject: str
    mailbox: UUID
    address: str
    # Strict ascending year order. Never infer a counter from surviving documents.
    counters: tuple[tuple[int, int], ...]
    notes: tuple[tuple[UUID, UUID, int, int], ...]
    fingerprint: str

    def validate(self):
        self._bindings()

    def _bindings(self):
        if type(self.counters) is not tuple or not 2 <= len(self.counters) <= 100:
            raise ValueError("Expected multiple annual counters")
        return _validate(self, self.counters, self.notes)


@dataclass(frozen=True, repr=False)
class DeliveryOwnersV3:
    """Complete separately reviewed delivery extract for one tenant's issuers."""

    owners: tuple[DeliveryV1 | DeliveryYearsV2, ...]

    def validate(self):
        self._bindings()

    def _bindings(self):
        if (
            type(self.owners) is not tuple
            or not 2 <= len(self.owners) <= 10
            or any(type(owner) not in (DeliveryV1, DeliveryYearsV2) for owner in self.owners)
        ):
            raise ValueError("Expected two to ten reviewed issuers")
        bindings = tuple((owner, *owner._bindings()) for owner in self.owners)
        first = self.owners[0]
        if any((owner.tenant, owner.company) != (first.tenant, first.company)
               for owner in self.owners):
            raise ValueError("Separate tenant and company review required")
        for attr in ("mailbox", "subject", "address"):
            if len({getattr(owner, attr) for owner in self.owners}) != len(self.owners):
                raise ValueError("Duplicate issuer binding")
        all_notes = [note for _, _, notes in bindings for note in notes]
        if (
            len(all_notes) > 100
            or sum(len(limits) for _, limits, _ in bindings) > 100
            or len({note[0] for note in all_notes}) != len(all_notes)
            or len({note[1] for note in all_notes}) != len(all_notes)
        ):
            raise ValueError("Duplicate or excessive delivery dependencies")
        return bindings


def _validate(approved, counters, notes):
    if (
        any(
            type(v) is not UUID or not v.int
            for v in (approved.tenant, approved.mailbox)
        )
        or any(
            type(v) is not str or not v or v.strip() != v
            for v in (approved.company, approved.subject, approved.address)
        )
        or type(approved.fingerprint) is not str
        or not re.fullmatch("[0-9a-f]{64}", approved.fingerprint)
        or type(notes) is not tuple
        or not 1 <= len(notes) <= 100
    ):
        raise ValueError("Invalid delivery approval")
    limits = {}
    previous = 999
    for pair in counters:
        if (
            type(pair) is not tuple
            or len(pair) != 2
            or type(pair[0]) is not int
            or not previous < pair[0] <= 9999
            or type(pair[1]) is not int
            or not 1 <= pair[1] < 999999
        ):
            raise ValueError("Invalid annual delivery counter")
        previous, counter = pair
        limits[previous] = counter
    for row in notes:
        if (
            type(row) is not tuple
            or len(row) != 4
            or any(type(v) is not UUID or not v.int for v in row[:2])
            or type(row[2]) is not int
            or type(row[3]) is not int
            or not 1 <= row[3] <= limits.get(row[2], 0)
        ):
            raise ValueError("Invalid delivery dependency")
    if (
        len({row[0] for row in notes}) != len(notes)
        or len({row[1] for row in notes}) != len(notes)
        or len({row[2:] for row in notes}) != len(notes)
    ):
        raise ValueError("Duplicate document, activity or annual number")
    return counters, notes


def fingerprint(rows):
    """Canonical digest over ordered, encrypted rows including timestamps."""

    def encode(value):
        if isinstance(value, datetime):
            return value.astimezone(timezone.utc).isoformat()
        if isinstance(value, UUID):
            return str(value)
        raise ValueError("Unsupported archive value")

    return sha256(
        json.dumps(rows, default=encode, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _check_store(db, manifests, status, *, writing=False):
    expected = {t.name: t for t in Base.metadata.tables.values()}
    # A deferred key cannot protect an allocation or issuer lookup at statement time.
    _require_tables(db, tuple(expected.values()), apply=writing)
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
    links = db.execute(text("""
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
    """))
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
    directory = db.execute(
        select(
            Owner.id, Owner.tenant_id, Owner.subject, Owner.address, Owner.status
        ).limit(len(manifests) + 1)
    ).all()
    expected_directory = {
        (manifest.mailbox, manifest.tenant, manifest.subject, manifest.address, status)
        for manifest in manifests
    }
    if len(directory) != len(manifests) or set(directory) != expected_directory:
        raise ValueError("Unapproved document directory")


def _read(db, count, years=1):
    return [
        [
            dict(r)
            for r in db.execute(
                select(table).order_by(*table.primary_key.columns).limit(limit + 1)
            ).mappings()
        ]
        for table, limit in zip(history, (years, count, count))
    ]


def _verify(rows, approved, decrypt, limits, notes):
    counters, documents, events = rows
    prefix = KINDS["delivery"][1]
    if (
        len(documents) != len(approved.notes)
        or len(events) != len(approved.notes)
        or counters
        != [
            dict(mailbox_id=approved.mailbox, series=f"{prefix}-{year}", number=counter)
            for year, counter in limits
        ]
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
        for key, event_id, year, sequence in notes:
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
                or doc.issued.year != year
                or doc.reference != f"{prefix}-{year}-{sequence:06d}"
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
        type(approved) not in (DeliveryV1, DeliveryYearsV2, DeliveryOwnersV3)
        or type(apply) is not bool
        or not callable(decrypt)
        or not db.in_transaction()
        or db.dialect.name != "postgresql"
        or source.dialect.name != "postgresql"
        or not source.hide_parameters
        or not db.engine.hide_parameters
    ):
        raise ValueError(
            "Expected protected rehearsal connections and delivery approval"
        )
    require_current_target(db)
    bindings = (approved._bindings() if isinstance(approved, DeliveryOwnersV3)
                else ((approved, *approved._bindings()),))
    manifests = tuple(owner for owner, _, _ in bindings)
    count = sum(len(notes) for _, _, notes in bindings)
    years = sum(len(limits) for _, limits, _ in bindings)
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
        _check_store(origin, manifests, "active")
        rows = _read(origin, count, years)
        if [len(batch) for batch in rows] != [years, count, count]:
            raise ValueError("Unreconciled delivery inventory")
        allowed = {owner.mailbox for owner in manifests}
        if any(row["mailbox_id"] not in allowed for batch in rows for row in batch):
            raise ValueError("Unapproved delivery owner")
        for owner, limits, notes in bindings:
            owned = [[row for row in batch if row["mailbox_id"] == owner.mailbox] for batch in rows]
            _verify(owned, owner, decrypt, limits, notes)

    def check(query, expected):
        if db.execute(query.with_for_update() if apply else query).all() != [expected]:
            raise ValueError("Inactive product, tenant and subject mapping required")

    with db.begin_nested():
        timeout = db.scalar(text("SHOW lock_timeout"))
        require_product_store(
            db, "business_documents", organisations, accounts, apply=apply
        )
        _check_store(db, manifests, "inactive", writing=apply)
        tenant = str(manifests[0].tenant)
        check(
            select(organisations.c.name, organisations.c.active).where(
                organisations.c.tenant == tenant
            ),
            (manifests[0].company, False),
        )
        for owner in manifests:
            check(
                select(accounts.c.active, accounts.c.permissions).where(
                    accounts.c.tenant == tenant, accounts.c.subject == owner.subject
                ),
                (False, []),
            )
        existing = _read(db, count, years)
        if any(existing) and existing != rows:
            raise ValueError("Conflicting or incomplete delivery target")
        inserted = apply and not any(existing)
        if inserted:
            for table, records in zip(history, rows):
                db.execute(table.insert(), records)
            if _read(db, count, years) != rows:
                raise ValueError("Delivery reconciliation failed")
        db.execute(
            text("SELECT set_config('lock_timeout', :value, true)"), {"value": timeout}
        )
    return dict(
        source=count,
        matched=count if any(existing) else 0,
        inserted=count if inserted else 0,
    )
