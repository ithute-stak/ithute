"""Read-only audit of two frozen, dedicated Office databases."""

from contextlib import contextmanager
from dataclasses import dataclass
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
def frozen_library(engine):
    if engine.dialect.name != "postgresql":
        raise ValueError("Dedicated PostgreSQL snapshots required")
    with engine.connect() as db, db.begin():
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        db.execute(text("SET LOCAL lock_timeout = '5s'"))
        db.execute(
            text("LOCK TABLE ONLY public.imail_office_versions IN ACCESS SHARE MODE")
        )
        table = checked_versions(db)
        name = db.scalar(text("SELECT current_database()"))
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


def verify_restore(source, restored, approved: LibraryV1):
    """Compare retained ciphertext before providing keys or opening the library."""
    if type(approved) is not LibraryV1 or source is restored:
        raise ValueError("Distinct snapshots and a v1 manifest required")
    owners = approved.expected()
    with frozen_library(source) as (origin, before), frozen_library(restored) as (
        target,
        after,
    ):
        if origin == target:
            raise ValueError("Use separately named disposable databases")
        count = compare_versions(approved.retained(), before, after)
    return dict(owners=owners, documents=len(approved.heads), revisions=count)
