"""Read-only audit of two frozen, dedicated Office databases."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from itertools import zip_longest
import re

from sqlalchemy import MetaData, inspect, select, text

from .store import KEEP, MAX_DOCUMENTS, register_versions


@dataclass(frozen=True, repr=False)
class LibraryV1:
    """Independently reviewed owner, document, kind and latest revision."""

    heads: tuple[tuple[str, str, str, int], ...]

    def expected(self):
        if type(self.heads) is not tuple or not self.heads:
            raise ValueError("A nonempty Office manifest is required")
        counts, seen = {}, set()
        for item in self.heads:
            if type(item) is not tuple or len(item) != 4:
                raise ValueError("Invalid Office manifest entry")
            owner, document, kind, head = item
            if (
                type(owner) is not str
                or not re.fullmatch("[0-9a-f]{64}", owner)
                or type(document) is not str
                or not re.fullmatch("[0-9a-f]{32}", document)
                or type(kind) is not str
                or kind not in ("docx", "xlsx", "pptx")
                or type(head) is not int
                or not 1 <= head <= 2147483646
                or (owner, document) in seen
            ):
                raise ValueError("Invalid or ambiguous Office document")
            seen.add((owner, document))
            counts[owner] = counts.get(owner, 0) + 1
            if counts[owner] > MAX_DOCUMENTS:
                raise ValueError("Office library exceeds the document limit")
        return len(counts)

    def retained(self):
        for owner, document, kind, head in sorted(self.heads):
            for revision in range(max(1, head - KEEP + 1), head + 1):
                yield owner, document, revision, kind


@dataclass(frozen=True, repr=False)
class SealedLibraryV1:
    """Externally reviewed heads and a digest of the original encrypted history."""

    library: LibraryV1
    digest: str

    def validate(self):
        if (
            type(self.library) is not LibraryV1
            or type(self.digest) is not str
            or not re.fullmatch("[0-9a-f]{64}", self.digest)
        ):
            raise ValueError("Expected a reviewed Office history digest")
        self.library.expected()


def history_digest(library, rows):
    """Stream retained rows in C order. Never use a suspect copy as its own proof."""
    if type(library) is not LibraryV1:
        raise ValueError("Expected a version 1 library")
    library.expected()
    digest = sha256(b"ithute.office.history.v1\n")
    for key, row in zip_longest(library.retained(), rows):
        if (
            key is None
            or row is None
            or len(row) != 7
            or tuple(row[:4]) != key
            or type(row[2]) is not int
            or type(row[4]) is not datetime
            or row[4].utcoffset() is None
            or not all(type(value) is str and value.strip() for value in row[5:])
        ):
            raise ValueError("Incomplete Office evidence")
        created = row[4].astimezone(timezone.utc).isoformat(timespec="microseconds")
        record = [*key, created, row[5], row[6]]
        digest.update(
            json.dumps(record, ensure_ascii=True, separators=(",", ":")).encode("ascii")
        )
        digest.update(b"\n")
    return digest.hexdigest()


def checked_versions(db):
    """Check a locked Office-only relation before any recovery operations."""
    catalog = inspect(db)
    if set(catalog.get_table_names(schema="public")) != {"imail_office_versions"}:
        raise ValueError("Dedicated Office database required")
    primary = catalog.get_pk_constraint("imail_office_versions", schema="public")
    if primary["constrained_columns"] != ["owner", "document", "revision"]:
        raise ValueError("Invalid Office revision identity")
    if not db.scalar(text("""
        SELECT c.relkind='r' AND NOT c.relrowsecurity AND NOT c.relhasrules
          AND EXISTS (SELECT 1 FROM pg_catalog.pg_index i
                      WHERE i.indrelid=c.oid AND i.indisprimary
                        AND i.indimmediate AND i.indisready AND i.indisvalid)
          AND NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint f
                          WHERE f.contype='f'
                            AND (f.conrelid=c.oid OR f.confrelid=c.oid))
          AND NOT EXISTS (SELECT 1 FROM pg_catalog.pg_trigger t
                          WHERE t.tgrelid=c.oid AND NOT t.tgisinternal)
          AND NOT EXISTS (SELECT 1 FROM pg_catalog.pg_inherits h
                          WHERE h.inhparent=c.oid OR h.inhrelid=c.oid)
        FROM pg_catalog.pg_class c
        WHERE c.oid='public.imail_office_versions'::regclass
    """)):
        raise ValueError("Incomplete Office relation")
    table = register_versions(MetaData(schema="public"))
    columns = catalog.get_columns(table.name, schema=table.schema)
    if len(columns) != len(table.c) or any(
        column["name"] not in table.c
        or column["nullable"]
        or column.get("computed")
        or column.get("identity")
        or column["type"].compile(dialect=db.dialect)
        != table.c[column["name"]].type.compile(dialect=db.dialect)
        for column in columns
    ):
        raise ValueError("Unexpected Office version schema")
    return table


def version_rows(db, table):
    c = table.c
    query = select(
        c.owner, c.document, c.revision, c.kind, c.created, c.title, c.payload
    ).order_by(c.owner.collate("C"), c.document.collate("C"), c.revision)
    return db.execute(query.execution_options(yield_per=1))


@contextmanager
def frozen_library(engine, *, seal=None):
    if engine.dialect.name != "postgresql":
        raise ValueError("Dedicated PostgreSQL snapshots required")
    with engine.connect() as db, db.begin():
        if getattr(db.connection.driver_connection, "autocommit", None) is not False:
            raise ValueError("An explicit Office source transaction is required")
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        if not db.scalar(text("""
            SELECT current_setting('transaction_read_only') = 'on'
                AND current_setting('transaction_isolation') = 'repeatable read'
        """)):
            raise ValueError("Office evidence requires a frozen read-only snapshot")
        db.execute(text("SET LOCAL lock_timeout = '5s'"))
        db.execute(
            text("LOCK TABLE ONLY public.imail_office_versions IN ACCESS SHARE MODE")
        )
        table = checked_versions(db)
        name = db.scalar(text("SELECT current_database()"))
        if seal is not None:
            if type(seal) is not SealedLibraryV1:
                raise ValueError("Invalid Office evidence")
            seal.validate()
            # Check the entire snapshot before making any row available to a
            # destination decoder. The second cursor sees the same MVCC snapshot.
            with version_rows(db, table) as evidence:
                if history_digest(seal.library, evidence) != seal.digest:
                    raise ValueError("Office history differs from reviewed evidence")
        with version_rows(db, table) as rows:
            yield name, rows


def compare_versions(expected, before, after):
    count = 0
    for key, left, right in zip_longest(expected, before, after):
        if (
            key is None
            or left is None
            or right is None
            or tuple(left[:4]) != key
            or tuple(left) != tuple(right)
            or left[4] is None
            or not all(type(field) is str and field.strip() for field in left[5:])
        ):
            raise ValueError("Office ownership, history or encrypted content mismatch")
        count += 1
    return count


def verify_restore(source, restored, approved: LibraryV1 | SealedLibraryV1):
    """Compare retained ciphertext before providing keys or opening the library."""
    seal = approved if type(approved) is SealedLibraryV1 else None
    if seal is not None:
        seal.validate()
        approved = seal.library
    if type(approved) is not LibraryV1 or source is restored:
        raise ValueError("Distinct snapshots and a v1 manifest required")
    owners = approved.expected()
    with (
        frozen_library(source, seal=seal) as (origin, before),
        frozen_library(restored) as (target, after),
    ):
        if origin == target:
            raise ValueError("Use separately named disposable databases")
        count = compare_versions(approved.retained(), before, after)
    return dict(owners=owners, documents=len(approved.heads), revisions=count)
