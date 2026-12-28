"""Explicit offline command. Never invoked by API startup."""

import argparse
import os

from psycopg import sql

from ..access.membership import Directory
from ..configuration.settings import load
from .database import MIGRATIONS, connect, revisions, verify


def migrate(settings, runtime):
    history = revisions()
    if not history or not settings.database_url:
        raise ValueError("Packaged migrations and an explicit target are required")
    with connect(settings.database_url, maintenance=True) as conn:
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtext('ithute_accounting_migrations'))"
        )
        safe = conn.execute(
            """
            SELECT 1 FROM pg_roles r WHERE rolname=%s AND rolcanlogin AND rolname<>current_user
            AND NOT (rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication)
            AND NOT EXISTS (SELECT FROM pg_auth_members WHERE member = r.oid)
            AND NOT has_database_privilege(rolname,current_database(),'CREATE')
        """,
            (runtime,),
        ).fetchone()
        if not safe:
            raise PermissionError("Supply a dedicated restricted runtime role")
        if conn.execute("SELECT to_regclass('accounting.revisions') AS id").fetchone()[
            "id"
        ]:
            applied = verify(conn)
        else:
            if conn.execute("""
                SELECT 1 FROM pg_namespace WHERE nspname NOT IN ('public','information_schema')
                AND nspname !~ '^pg_' UNION ALL
                SELECT 1 FROM pg_class WHERE relnamespace='public'::regnamespace UNION ALL
                SELECT 1 FROM pg_proc WHERE pronamespace='public'::regnamespace
            """).fetchone():
                raise ValueError(
                    "Initial migration requires an empty dedicated database"
                )
            target = sql.Identifier(conn.info.dbname)
            conn.execute(
                sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(target)
            )
            conn.execute(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    target, sql.Identifier(runtime)
                )
            )
            conn.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
            conn.execute("CREATE SCHEMA accounting")
            conn.execute("""CREATE TABLE accounting.revisions (
                revision text PRIMARY KEY, digest text NOT NULL,
                applied_at timestamptz NOT NULL DEFAULT now(), runtime name NOT NULL)""")
            applied = 0
        if conn.execute(
            "SELECT FROM accounting.revisions WHERE runtime<>%s", (runtime,)
        ).fetchone():
            raise ValueError("Unexpected runtime role")
        for filename, digest in history[applied:]:
            conn.execute((MIGRATIONS / filename).read_text())
            conn.execute(
                "INSERT INTO accounting.revisions(revision,digest,runtime) VALUES (%s,%s,%s)",
                (filename, digest, runtime),
            )
        for grant in (
            "GRANT USAGE ON SCHEMA accounting TO {}",
            "GRANT SELECT ON accounting.products, accounting.warehouses, accounting.locations, accounting.stock_moves, accounting.stock_layers TO {}",
            "GRANT INSERT(company_id,code,name) ON accounting.warehouses TO {}",
            "GRANT INSERT(company_id,code,name,warehouse_id) ON accounting.locations TO {}",
            "GRANT INSERT(company_id,code,name,kind,costing,stock_account,cogs_account,variance_account,reorder_level) ON accounting.products TO {}",
            "GRANT EXECUTE ON FUNCTION accounting.move_stock(uuid,jsonb) TO {}",
            "GRANT SELECT ON accounting.cashbooks, accounting.cash_commands, accounting.bank_statements, accounting.bank_rows, accounting.bank_matches TO {}",
            "GRANT INSERT(company_id,account_id,kind) ON accounting.cashbooks TO {}",
            "GRANT EXECUTE ON FUNCTION accounting.request_cash(uuid,jsonb), accounting.import_statement(uuid,jsonb), accounting.match_bank(uuid,uuid,uuid,integer), accounting.unmatch_bank(uuid,uuid,text) TO {}",
            "GRANT SELECT ON accounting.suppliers, accounting.purchases, accounting.ap_allocations TO {}",
            "GRANT INSERT(company_id,code,name,email), UPDATE(name,email,active) ON accounting.suppliers TO {}",
            "GRANT EXECUTE ON FUNCTION accounting.record_purchase(uuid,jsonb) TO {}",
            "GRANT SELECT ON accounting.customers, accounting.sales, accounting.allocations TO {}",
            "GRANT INSERT(company_id,code,name,email), UPDATE(name,email,active) ON accounting.customers TO {}",
            "GRANT EXECUTE ON FUNCTION accounting.record_sale(uuid,jsonb) TO {}",
            "GRANT SELECT ON accounting.journals, accounting.journal_lines, accounting.posting_rules TO {}",
            "GRANT INSERT(company_id,source,kind,debit,credit,tax,enabled) ON accounting.posting_rules TO {}",
            "GRANT EXECUTE ON FUNCTION accounting.submit(uuid,jsonb), accounting.decide(uuid,uuid,text) TO {}",
            "GRANT SELECT ON accounting.revisions, accounting.companies, accounting.memberships, accounting.audit TO {}",
            "GRANT SELECT, INSERT ON accounting.accounts, accounting.fiscal_years TO {}",
            "GRANT SELECT, INSERT(company_id, year_id, year_starts, year_ends, starts, ends), UPDATE(closed) ON accounting.periods TO {}",
        ):
            conn.execute(sql.SQL(grant).format(sql.Identifier(runtime)))
        verify(conn)


def bootstrap(settings):
    """Register configuration once. Never re-grant, reconcile or overwrite on restart."""
    with connect(settings.database_url, maintenance=True) as conn:
        if verify(conn) != len(revisions()):
            raise ValueError("Apply migrations first")
        for company in settings.catalog.companies:
            conn.execute(
                """INSERT INTO accounting.companies(company_id,slug,name,currency,timezone)
                         VALUES (%s,%s,%s,%s,%s) ON CONFLICT(company_id) DO NOTHING""",
                (
                    company.id,
                    company.slug,
                    company.name,
                    company.currency,
                    company.timezone,
                ),
            )
            current = conn.execute(
                """SELECT company_id AS id,slug,name,currency,timezone
                                FROM accounting.companies WHERE company_id=%s""",
                (company.id,),
            ).fetchone()
            if current != company.model_dump():
                raise ValueError(
                    "Company configuration conflicts with existing records"
                )


def provision(settings):
    """Explicit initial assignments. Existing roles and revocations always win."""
    Directory(settings.catalog.companies, settings.access.members)
    with connect(settings.database_url, maintenance=True) as conn:
        if verify(conn) != len(revisions()):
            raise ValueError("Apply migrations first")
        for member in settings.access.members:
            for grant in member.grants:
                conn.execute(
                    """INSERT INTO accounting.memberships(company_id,subject,role)
                    VALUES (%s,%s,%s) ON CONFLICT(company_id,subject) DO NOTHING""",
                    (grant.company_id, member.subject, grant.role),
                )
                row = conn.execute(
                    """SELECT active,role FROM accounting.memberships
                    WHERE company_id=%s AND subject=%s""",
                    (grant.company_id, member.subject),
                ).fetchone()
                if not row["active"] or row["role"] != grant.role:
                    raise ValueError("Existing membership requires explicit review")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["upgrade", "bootstrap", "provision"])
    parser.add_argument("--runtime")
    args = parser.parse_args()
    config = load(
        {
            **os.environ,
            "ACCOUNTING_DATABASE_URL": os.environ["ACCOUNTING_MIGRATION_URL"],
        }
    )
    if args.action == "upgrade":
        migrate(config, args.runtime)
    elif args.action == "bootstrap":
        bootstrap(config)
    else:
        provision(config)
