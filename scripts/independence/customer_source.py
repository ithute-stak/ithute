"""Fail closed on ambiguous offline Customer Operations v1 sources."""

from sqlalchemy import text

PROFILE = ("customer_profiles", "tenants")
APPLICATION = (*PROFILE, "tenant_memberships", "users")
THREAD = ("support_ticket_messages", "support_tickets")


def require_source(db, tables):
    """Check the declared read set without changing source access policy."""
    if tables is PROFILE:
        db.execute(
            text(
                "LOCK TABLE ONLY public.customer_profiles, ONLY public.tenants IN ACCESS SHARE MODE"
            )
        )
    elif tables is APPLICATION:
        db.execute(
            text(
                "LOCK TABLE ONLY public.customer_profiles, ONLY public.tenant_memberships, ONLY public.tenants, ONLY public.users IN ACCESS SHARE MODE"
            )
        )
    elif tables is THREAD:
        db.execute(
            text(
                "LOCK TABLE ONLY public.support_ticket_messages, ONLY public.support_tickets IN ACCESS SHARE MODE"
            )
        )
    else:
        raise ValueError("Unrecognized customer source contract")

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
        raise ValueError("Filtered or ambiguous customer source")
    if tables is THREAD:
        required = {("support_tickets", ("ticket_number",))}
        links = {("support_ticket_messages", "ticket_id", "support_tickets")}
    else:
        required = {("customer_profiles", ("tenant_id",))}
        links = {("customer_profiles", "tenant_id", "tenants")}
        if tables is APPLICATION:
            required.add(("tenant_memberships", ("tenant_id", "user_id")))
            links.add(("tenant_memberships", "tenant_id", "tenants"))
            links.add(("tenant_memberships", "user_id", "users"))
    if not required <= unique:
        raise ValueError("Missing customer uniqueness guarantee")

    actual = db.execute(
        text("""
        SELECT child.relname, fk.attname, parent.relname
        FROM pg_catalog.pg_constraint f
        JOIN pg_catalog.pg_class child ON child.oid=f.conrelid
        JOIN pg_catalog.pg_class parent ON parent.oid=f.confrelid
        JOIN pg_catalog.pg_attribute fk ON fk.attrelid=child.oid AND fk.attnum=f.conkey[1]
        JOIN pg_catalog.pg_attribute pk ON pk.attrelid=parent.oid AND pk.attnum=f.confkey[1]
        WHERE f.contype='f' AND f.convalidated AND cardinality(f.conkey)=1
          AND pk.attname='id' AND child.relnamespace='public'::regnamespace
          AND parent.relnamespace=child.relnamespace
          AND child.relname=ANY(CAST(:tables AS text[]))
        """),
        {"tables": list(tables)},
    )
    if not links <= set(actual.tuples()):
        raise ValueError("Missing customer parent constraint")
