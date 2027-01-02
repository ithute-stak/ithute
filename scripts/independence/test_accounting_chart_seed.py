"""Run explicitly. Only synthetic data and disposable databases are used."""

from dataclasses import replace
from uuid import uuid4


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from psycopg.rows import dict_row
    from sqlalchemy import text
    from ithute_accounting.configuration.settings import load
    from ithute_accounting.persistence.chart_seed import ChartSeedV1, _matches, stage
    from ithute_accounting.persistence.chart_recovery import inventory
    from ithute_accounting.persistence.database import MIGRATIONS
    from ithute_accounting.persistence.models import ChartEntry
    from .accounting_chart_seed import snapshot
    from .rehearse import disposable
    from .test_customer_profile_seed import reject

    company = load({}).catalog.companies[0]
    ids = sorted([uuid4(), uuid4()])
    mapping = ChartSeedV1(
        company,
        (
            ChartEntry(
                company_id=company.id,
                id=ids[0],
                code="200",
                name="Payables",
                kind="liability",
            ),
            ChartEntry(
                company_id=company.id, id=ids[1], code="100", name="Cash", kind="asset"
            ),
        ),
    )
    approval = mapping.review()
    with disposable() as (fresh, pg):
        source, projection, restored = [
            fresh("chart_" + key) for key in ("source", "projection", "restored")
        ]
        with source.begin() as db:
            db.execute(text("""
                CREATE TABLE public.gl_accounts(
                    code varchar(48) PRIMARY KEY, name varchar(160) NOT NULL,
                    kind varchar(16) NOT NULL, currency varchar(3) NOT NULL,
                    active boolean NOT NULL);
                CREATE TABLE public.gl_journals(id uuid PRIMARY KEY);
                CREATE TABLE public.gl_postings(
                    journal_id uuid REFERENCES public.gl_journals, position integer,
                    account varchar(48) NOT NULL REFERENCES public.gl_accounts,
                    PRIMARY KEY(journal_id,position));
                CREATE TABLE public.gl_posting_policies(version integer PRIMARY KEY);
                CREATE TABLE public.gl_source_postings(
                    event varchar(24),source_id uuid,PRIMARY KEY(event,source_id));
            """))
            db.execute(
                text("""
                INSERT INTO public.gl_accounts VALUES
                  ('200','Payables','liability',:currency,true),('100','Cash','asset',:currency,true)
            """),
                dict(currency=company.currency),
            )

        def capture():
            return snapshot(source, mapping, approval)

        batch = capture()
        assert batch == mapping and batch.review() == approval
        reject(
            lambda: snapshot(
                source.execution_options(isolation_level="AUTOCOMMIT"),
                mapping,
                approval,
            )
        )
        reject(
            lambda: snapshot(
                source, replace(mapping, entries=mapping.entries[:1]), approval
            )
        )
        reject(
            lambda: snapshot(
                source, replace(mapping, entries=mapping.entries * 2), approval
            )
        )
        reject(
            lambda: snapshot(
                source,
                mapping,
                replace(approval, company=company.model_copy(update={"id": uuid4()})),
            )
        )
        reject(lambda: snapshot(source, mapping, replace(approval, digest="0" * 64)))
        for change, undo in (
            (
                "ALTER TABLE gl_accounts ADD COLUMN company_id uuid DEFAULT gen_random_uuid()",
                "ALTER TABLE gl_accounts DROP COLUMN company_id",
            ),
            (
                "ALTER TABLE gl_accounts ADD COLUMN parent_code varchar(48)",
                "ALTER TABLE gl_accounts DROP COLUMN parent_code",
            ),
            (
                "ALTER TABLE gl_accounts ADD COLUMN id uuid DEFAULT gen_random_uuid()",
                "ALTER TABLE gl_accounts DROP COLUMN id",
            ),
            (
                "ALTER TABLE gl_accounts ALTER COLUMN name DROP NOT NULL",
                "ALTER TABLE gl_accounts ALTER COLUMN name SET NOT NULL",
            ),
            (
                "ALTER TABLE gl_accounts ALTER COLUMN name TYPE text",
                "ALTER TABLE gl_accounts ALTER COLUMN name TYPE varchar(160)",
            ),
            (
                "ALTER TABLE gl_postings DROP CONSTRAINT gl_postings_account_fkey; "
                "ALTER TABLE gl_postings ADD FOREIGN KEY(account) REFERENCES gl_accounts ON DELETE CASCADE",
                "ALTER TABLE gl_postings DROP CONSTRAINT gl_postings_account_fkey; "
                "ALTER TABLE gl_postings ADD FOREIGN KEY(account) REFERENCES gl_accounts",
            ),
            (
                "ALTER TABLE gl_accounts ENABLE ROW LEVEL SECURITY",
                "ALTER TABLE gl_accounts DISABLE ROW LEVEL SECURITY",
            ),
            (
                "ALTER TABLE gl_postings ENABLE ROW LEVEL SECURITY",
                "ALTER TABLE gl_postings DISABLE ROW LEVEL SECURITY",
            ),
            (
                "INSERT INTO gl_journals VALUES (gen_random_uuid())",
                "DELETE FROM gl_journals",
            ),
            (
                "INSERT INTO gl_posting_policies VALUES (1)",
                "DELETE FROM gl_posting_policies",
            ),
            (
                "INSERT INTO gl_source_postings VALUES ('fixture',gen_random_uuid())",
                "DELETE FROM gl_source_postings",
            ),
            (
                "CREATE TABLE extra_link(code text REFERENCES gl_accounts)",
                "DROP TABLE extra_link",
            ),
            (
                "ALTER TABLE gl_postings DROP CONSTRAINT gl_postings_account_fkey",
                "ALTER TABLE gl_postings ADD FOREIGN KEY(account) REFERENCES gl_accounts",
            ),
            (
                "UPDATE gl_accounts SET name='Changed' WHERE code='100'",
                "UPDATE gl_accounts SET name='Cash' WHERE code='100'",
            ),
            (
                "UPDATE gl_accounts SET active=false",
                "UPDATE gl_accounts SET active=true",
            ),
            (
                "UPDATE gl_accounts SET currency='XXX'",
                "UPDATE gl_accounts SET currency=:currency",
            ),
            (
                "INSERT INTO gl_accounts VALUES ('300','Other','asset',:currency,true)",
                "DELETE FROM gl_accounts WHERE code='300'",
            ),
        ):
            with source.begin() as db:
                db.execute(text(change), dict(currency=company.currency))
            reject(capture)
            with source.begin() as db:
                db.execute(text(undo), dict(currency=company.currency))
            assert capture() == batch

        # Test the actual account DDL, but do not pretend that this small projection
        # has the full migrations. The full owner and runtime checks use tests/postgres.sh.
        ddl = (MIGRATIONS / "001_foundation.sql").read_text()
        review_id = uuid4()
        actor = "chart.v1." + review_id.hex
        with projection.begin() as db:
            db.execute(text("CREATE SCHEMA accounting"))
            for name in ("companies", "accounts", "audit"):
                statement = ddl[ddl.index("CREATE TABLE accounting." + name + " (") :]
                db.execute(text(statement.split(";", 1)[0]))
            db.execute(
                text(
                    "CREATE TABLE accounting.journal_lines(company_id uuid, account_id uuid)"
                )
            )
            db.execute(
                text(
                    "INSERT INTO accounting.companies VALUES (:id,:slug,:name,:currency,:timezone)"
                ),
                company.model_dump(),
            )
            db.exec_driver_sql(
                ddl[
                    ddl.index("CREATE FUNCTION accounting.record_change()") : ddl.index(
                        "REVOKE ALL ON FUNCTION accounting.record_change()"
                    )
                ]
            )
            db.exec_driver_sql(
                """CREATE TRIGGER record_change AFTER INSERT OR UPDATE
                ON accounting.accounts FOR EACH ROW EXECUTE FUNCTION accounting.record_change()"""
            )
            db.execute(
                text("SELECT set_config('accounting.subject', :actor, true)"),
                {"actor": actor},
            )
            db.execute(
                text(
                    "INSERT INTO accounting.accounts VALUES (:company_id,:id,:code,:name,:kind,:parent_id)"
                ),
                [row.model_dump() for row in batch.entries],
            )
        pg("pg_dump", "-Fc", "-f", "chart.dump", "chart_projection")
        pg("pg_restore", "-e", "-1", "-d", "chart_restored", "chart.dump")
        for engine in (projection, restored):
            with engine.begin() as db:
                conn = db.connection.driver_connection
                conn.row_factory = dict_row
                assert inventory(conn, company) == approval
                assert _matches(conn, batch, actor)
                reject(lambda: _matches(conn, batch, "different"))
                with conn.transaction(force_rollback=True):
                    conn.execute(
                        "UPDATE accounting.accounts SET name='Altered' WHERE code='100'"
                    )
                    assert inventory(conn, company) != approval
                    reject(lambda: _matches(conn, batch, actor))
                assert _matches(conn, batch, actor)
                conn.execute("SET LOCAL search_path = pg_catalog")
                try:
                    stage(conn, batch, approval, review_id, apply=True)
                except PermissionError:
                    pass
                else:
                    raise AssertionError("Privileged fixture connection accepted")
                conn.execute(
                    "INSERT INTO accounting.journal_lines VALUES (%s,%s)",
                    (company.id, uuid4()),
                )
                reject(lambda: inventory(conn, company))
                db.rollback()
            engine.dispose()
        assert capture() == mapping
        source.dispose()
    print(
        "Reviewed corporate chart v1 passed schema drift checks, code mapping, conflicts, history vetoes and projected restore"
    )


if __name__ == "__main__":
    run()
