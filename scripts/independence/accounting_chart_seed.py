"""Explicit offline mapping of the legacy corporate chart before its first use.

There is no tenant key on gl_accounts. Ownership and the per-code target UUIDs
must be independently approved. No account identifier is derived from a name.
"""

from sqlalchemy import text
from ithute_accounting.persistence.chart_seed import ChartSeedV1
from ithute_accounting.persistence.chart_recovery import chart_index
from ithute_accounting.persistence.models import ChartEntry

from .source_contract import freeze_source


def snapshot(source, mapping, approved):
    """Read the complete catalog from one trusted offline source, without history."""
    chart_index((approved,))
    if type(mapping) is not ChartSeedV1 or mapping.review() != approved:
        raise ValueError("Company or approved chart mismatch")
    expected = {entry.code: entry for entry in mapping.entries}
    with source.connect() as db, db.begin():
        freeze_source(db)
        db.execute(text("""
            LOCK TABLE ONLY public.gl_accounts, ONLY public.gl_journals,
                ONLY public.gl_postings, ONLY public.gl_posting_policies,
                ONLY public.gl_source_postings IN ACCESS SHARE MODE NOWAIT
        """))
        if db.scalar(text("""
            SELECT count(*) FROM pg_catalog.pg_class c
            WHERE c.relnamespace='public'::regnamespace
              AND c.relname IN ('gl_accounts','gl_journals','gl_postings',
                                'gl_posting_policies','gl_source_postings')
              AND c.relkind='r' AND NOT c.relispartition AND NOT c.relrowsecurity
              AND NOT c.relhasrules AND NOT EXISTS (
                  SELECT FROM pg_catalog.pg_inherits WHERE inhrelid=c.oid OR inhparent=c.oid)
        """)) != 5:
            raise ValueError("Incomplete corporate ledger visibility")
        # The v1 source is the global, flat, code-keyed chart in 0107.
        # Selecting only known columns could erase ownership or a source ID.
        columns = db.execute(text("""
            SELECT a.attname, pg_catalog.format_type(a.atttypid, a.atttypmod),
                   a.attnotnull AND a.attgenerated = '' AND a.attidentity = ''
            FROM pg_catalog.pg_attribute a
            WHERE a.attrelid='public.gl_accounts'::regclass
              AND a.attnum > 0 AND NOT a.attisdropped
        """)).all()
        if set(columns) != {
            ("code", "character varying(48)", True),
            ("name", "character varying(160)", True),
            ("kind", "character varying(16)", True),
            ("currency", "character varying(3)", True),
            ("active", "boolean", True),
        }:
            raise ValueError("Unreviewed corporate account schema")
        if not db.scalar(text("""
            SELECT EXISTS(
                SELECT FROM pg_catalog.pg_index i
                JOIN pg_catalog.pg_attribute a ON a.attrelid=i.indrelid AND a.attnum=i.indkey[0]
                WHERE i.indrelid='public.gl_accounts'::regclass AND i.indisprimary
                  AND i.indisvalid AND i.indisready AND i.indimmediate
                  AND i.indnkeyatts=1 AND a.attname='code')
        """)):
            raise ValueError("Missing stable account code")
        links = db.execute(text("""
            SELECT f.conrelid='public.gl_postings'::regclass AND f.convalidated
                AND NOT f.condeferrable AND cardinality(f.conkey)=1
                AND f.confdeltype='a' AND f.confupdtype='a' AND f.confmatchtype='s'
                AND src.attname='account' AND dst.attname='code'
            FROM pg_catalog.pg_constraint f
            JOIN pg_catalog.pg_attribute src ON src.attrelid=f.conrelid AND src.attnum=f.conkey[1]
            JOIN pg_catalog.pg_attribute dst ON dst.attrelid=f.confrelid AND dst.attnum=f.confkey[1]
            WHERE f.contype='f' AND ('public.gl_accounts'::regclass IN (f.conrelid, f.confrelid))
        """)).scalars().all()
        if links != [True]:
            raise ValueError("Unmapped chart dependency")
        if db.scalar(text("""
            SELECT EXISTS(SELECT FROM public.gl_journals)
                OR EXISTS(SELECT FROM public.gl_postings)
                OR EXISTS(SELECT FROM public.gl_posting_policies)
                OR EXISTS(SELECT FROM public.gl_source_postings)
        """)):
            raise ValueError("Ledger history requires separate reconciliation")
        rows = db.execute(
            text("""
            SELECT code, name, kind, currency, active FROM public.gl_accounts
            ORDER BY code LIMIT :limit
        """),
            {"limit": len(expected) + 1},
        ).all()
    if len(rows) != len(expected) or {r.code for r in rows} != set(expected):
        raise ValueError("Whole reviewed chart required")
    result = []
    for row in rows:
        if row.active is not True or row.currency != mapping.company.currency:
            raise ValueError("Inactive or foreign currency account")
        result.append(
            ChartEntry(
                company_id=mapping.company.id,
                id=expected[row.code].id,
                code=row.code,
                name=row.name,
                kind=row.kind,
            )
        )
    candidate = ChartSeedV1(
        mapping.company, tuple(sorted(result, key=lambda entry: entry.id))
    )
    if candidate != mapping or candidate.review() != approved:
        raise ValueError("Account details changed since review")
    return candidate
