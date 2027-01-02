"""Offline checks for product identity, ownership and historical dependencies."""

from sqlalchemy import UniqueConstraint, select, text


def _require_tables(db, tables, *, apply):
    # Only product metadata enters identifiers, never operator or source values.
    names = sorted(table.fullname for table in tables)
    relations = ", ".join(
        "ONLY " + db.dialect.identifier_preparer.format_table(t)
        for t in sorted(tables, key=lambda t: t.fullname)
    )
    mode = "SHARE ROW EXCLUSIVE" if apply else "ACCESS SHARE"
    original = db.scalar(text("SHOW lock_timeout"))
    if db.scalar(
        text(
            "SELECT setting::int FROM pg_catalog.pg_settings WHERE name='lock_timeout'"
        )
    ) not in range(1, 5001):
        db.execute(text("SET LOCAL lock_timeout = '5s'"))
    db.execute(text(f"LOCK TABLE {relations} IN {mode} MODE"))
    db.execute(
        text("SELECT set_config('lock_timeout', :timeout, true)"), {"timeout": original}
    )
    # Compare all key columns in declared order as well as row visibility.
    actual = db.execute(
        text("""
        SELECT n.nspname || '.' || c.relname,
               ARRAY(SELECT a.attname::text FROM unnest(i.indkey) WITH ORDINALITY k(num, pos)
                     JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid AND a.attnum=k.num
                     WHERE k.pos<=i.indnkeyatts ORDER BY k.pos)
        FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
        JOIN pg_catalog.pg_index i ON i.indrelid=c.oid
        WHERE c.oid=ANY(CAST(:names AS regclass[]))
          AND c.relkind='r' AND NOT c.relispartition AND NOT c.relrowsecurity
          AND NOT c.relhasrules AND i.indisprimary AND i.indisvalid
          AND i.indisready AND i.indimmediate
          AND NOT EXISTS (SELECT FROM pg_catalog.pg_inherits
                          WHERE inhparent=c.oid OR inhrelid=c.oid)
          AND NOT EXISTS (SELECT FROM pg_catalog.pg_trigger
                          WHERE tgrelid=c.oid AND NOT tgisinternal)
    """),
        {"names": names},
    )
    keys = [(t.fullname, tuple(t.primary_key.columns.keys())) for t in tables]
    if sorted((name, tuple(columns)) for name, columns in actual) != sorted(keys):
        raise ValueError("Filtered, unkeyed or extended target table")

    unique = db.execute(
        text("""
        SELECT n.nspname || '.' || c.relname,
               ARRAY(SELECT a.attname::text FROM unnest(i.indkey) WITH ORDINALITY k(num, pos)
                     JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid AND a.attnum=k.num
                     WHERE k.pos<=i.indnkeyatts ORDER BY k.pos)
        FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
        JOIN pg_catalog.pg_index i ON i.indrelid=c.oid
        WHERE c.oid=ANY(CAST(:names AS regclass[]))
          AND i.indisunique AND i.indisvalid AND i.indisready AND i.indimmediate
          AND i.indpred IS NULL AND i.indexprs IS NULL
    """),
        {"names": names},
    )
    required = {
        (t.fullname, tuple(key.columns.keys()))
        for t in tables
        for key in t.constraints
        if isinstance(key, UniqueConstraint)
    }
    if not required <= {(name, tuple(columns)) for name, columns in unique}:
        raise ValueError("Missing target uniqueness guarantee")


def require_product_store(db, product, *parents, apply):
    """Pin the deployment before inspecting any product-specific tables."""
    from ithute_shared.login.storage import deployment

    # A row lock on the existing deployment cannot prevent another product
    # being inserted. Take the offline table locks before reading any owners.
    _require_tables(db, (deployment,), apply=apply)
    query = select(deployment.c.product)
    if db.execute(query.with_for_update() if apply else query).all() != [(product,)]:
        raise ValueError("Wrong product")
    if parents:
        _require_tables(db, parents, apply=apply)


def require_owner_store(db, product, account, *, apply):
    """Check the inactive mapping tables before looking up individual owners."""
    from ithute_shared.login.organisations import organisations
    from ithute_shared.login.storage import accounts

    require_product_store(db, product, organisations, accounts, account, apply=apply)


def require_history_store(db, *tables, apply):
    """Check the declared tables and both directions of their links under lock."""
    _require_tables(db, tables, apply=apply)
    names = sorted(table.fullname for table in tables)
    # Include references from other schemas. Match the complete ordered keys,
    # including the tenant part of Hosting's database-to-project relationship.
    links = db.execute(
        text("""
        SELECT cn.nspname || '.' || child.relname, pn.nspname || '.' || parent.relname,
               ARRAY(SELECT a.attname::text FROM unnest(f.conkey) WITH ORDINALITY k(num, pos)
                     JOIN pg_catalog.pg_attribute a ON a.attrelid=child.oid AND a.attnum=k.num
                     ORDER BY k.pos),
               ARRAY(SELECT a.attname::text FROM unnest(f.confkey) WITH ORDINALITY k(num, pos)
                     JOIN pg_catalog.pg_attribute a ON a.attrelid=parent.oid AND a.attnum=k.num
                     ORDER BY k.pos),
               f.convalidated AND NOT f.condeferrable AND f.confdeltype='a'
               AND f.confupdtype='a' AND f.confmatchtype='s'
        FROM pg_catalog.pg_constraint f
        JOIN pg_catalog.pg_class child ON f.conrelid=child.oid
        JOIN pg_catalog.pg_namespace cn ON cn.oid=child.relnamespace
        JOIN pg_catalog.pg_class parent ON f.confrelid=parent.oid
        JOIN pg_catalog.pg_namespace pn ON pn.oid=parent.relnamespace
        WHERE f.contype='f' AND (f.conrelid=ANY(CAST(:names AS regclass[]))
                            OR f.confrelid=ANY(CAST(:names AS regclass[])))
    """),
        {"names": names},
    )
    expected = [
        (
            t.fullname,
            fk.referred_table.fullname,
            [e.parent.name for e in fk.elements],
            [e.column.name for e in fk.elements],
            True,
        )
        for t in tables
        for fk in t.foreign_key_constraints
    ]
    if sorted(tuple(row) for row in links) != sorted(expected):
        raise ValueError("Missing or unexpected target history dependency")
