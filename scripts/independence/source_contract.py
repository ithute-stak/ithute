"""Catalog checks shared by the offline, versioned PostgreSQL rehearsals."""

from sqlalchemy import text


def require_keys(db, tables, required, links):
    """Verify keys on locked, unfiltered tables in the frozen public schema."""
    rows = db.execute(
        text("""
        SELECT c.relname, i.indisprimary,
               ARRAY(SELECT a.attname::text FROM unnest(i.indkey) WITH ORDINALITY k(num,pos)
                     JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid AND a.attnum=k.num
                     WHERE k.pos<=i.indnkeyatts ORDER BY k.pos)
        FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
        JOIN pg_catalog.pg_index i ON i.indrelid=c.oid
        WHERE n.nspname='public' AND c.relname=ANY(CAST(:tables AS text[]))
          AND c.relkind='r' AND NOT c.relispartition AND NOT c.relrowsecurity
          AND NOT c.relhasrules AND NOT EXISTS (
            SELECT 1 FROM pg_catalog.pg_inherits h
            WHERE h.inhparent=c.oid OR h.inhrelid=c.oid)
          AND i.indisunique AND i.indisvalid AND i.indisready AND i.indimmediate
          AND i.indpred IS NULL AND i.indexprs IS NULL
        """),
        {"tables": list(tables)},
    )
    unique = set()
    primary = set()
    for name, is_primary, keys in rows:
        unique.add((name, tuple(keys)))
        if is_primary and keys == ["id"]:
            primary.add(name)
    if primary != set(tables):
        raise ValueError("Filtered or ambiguous source")
    if not required <= unique:
        raise ValueError("Missing source uniqueness guarantee")

    actual = db.execute(
        text("""
        SELECT child.relname, fk.attname, parent.relname, pk.attname,
               f.convalidated, cardinality(f.conkey), parent.relnamespace=child.relnamespace
        FROM pg_catalog.pg_constraint f
        JOIN pg_catalog.pg_class child ON child.oid=f.conrelid
        JOIN pg_catalog.pg_class parent ON parent.oid=f.confrelid
        JOIN pg_catalog.pg_attribute fk ON fk.attrelid=child.oid AND fk.attnum=ANY(f.conkey)
        JOIN pg_catalog.pg_attribute pk ON pk.attrelid=parent.oid AND pk.attnum=f.confkey[1]
        WHERE f.contype='f' AND child.relnamespace='public'::regnamespace
          AND child.relname=ANY(CAST(:tables AS text[]))
        """),
        {"tables": list(tables)},
    )
    # A duplicate link is a schema change, even when the two names agree.
    expected = {(child, column) for child, column, _ in links}
    matched = [tuple(row) for row in actual if (row[0], row[1]) in expected]
    if len(matched) != len(links) or set(matched) != {
        (*link, "id", True, 1, True) for link in links
    }:
        raise ValueError("Missing or ambiguous source parent constraint")


def require_current_target(db):
    """Post-lock ownership checks must see changes committed before lock acquisition."""
    if (
        db.dialect.name != "postgresql"
        or not db.in_transaction()
        or getattr(db.connection.driver_connection, "autocommit", None) is not False
        or db.scalar(text("SHOW transaction_isolation")) != "read committed"
    ):
        raise ValueError("Current caller-owned target transaction required")


def freeze_source(db):
    """Check the actual PostgreSQL transaction before any evidence reads."""
    if (
        db.dialect.name != "postgresql"
        or not db.in_transaction()
        or getattr(db.connection.driver_connection, "autocommit", None) is not False
    ):
        raise ValueError("Source transaction required")
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    if not db.scalar(text("""
        SELECT current_setting('transaction_read_only')='on'
           AND current_setting('transaction_isolation')='repeatable read'
    """)):
        raise ValueError("Source must be a frozen read-only snapshot")
