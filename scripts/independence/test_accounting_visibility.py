"""Synthetic scope checks on disposable PostgreSQL. No supplied connection or credentials."""

from uuid import uuid4


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from psycopg import sql
    from psycopg.rows import dict_row
    from ithute_accounting.persistence.journal_recovery import (
        _COMPANY_TABLES,
        _require_scope,
        _require_runtime_privileges,
    )
    from .rehearse import disposable

    with disposable() as (fresh, _):
        engine = fresh("accounting_visibility")
        company, other = uuid4(), uuid4()
        try:
            with engine.connect() as conn:
                db = conn.connection.driver_connection
                db.row_factory = dict_row
                db.execute("CREATE ROLE scope_reader NOLOGIN")
                db.execute("CREATE SCHEMA accounting")
                db.execute("GRANT USAGE ON SCHEMA accounting TO scope_reader")
                relations = (*_COMPANY_TABLES, "audit", "memberships")
                for table in relations:
                    db.execute(
                        sql.SQL("CREATE TABLE accounting.{}(company_id uuid)").format(
                            sql.Identifier(table)
                        )
                    )
                db.execute(
                    "ALTER TABLE accounting.memberships ADD subject text, ADD role text, ADD active boolean"
                )
                db.execute(
                    "GRANT SELECT ON ALL TABLES IN SCHEMA accounting TO scope_reader"
                )

                def probe(allowed, *selector):
                    db.execute("SET LOCAL ROLE scope_reader")
                    try:
                        _require_scope(db, *selector)
                    except PermissionError as exc:
                        assert (
                            not allowed
                            and str(exc) == "Runtime reader exceeded approved scope"
                        )
                    else:
                        assert allowed, "Unexpected row visibility accepted"
                    finally:
                        db.execute("RESET ROLE")

                probe(True)
                with db.transaction(force_rollback=True):
                    # Deliberately empty tables can pass the visibility check even
                    # with row security off or a write grant on a protected column.
                    db.execute("CREATE TABLE accounting.revisions(revision text)")
                    db.execute("GRANT SELECT ON accounting.revisions TO scope_reader")
                    db.execute("ALTER TABLE accounting.customers ADD COLUMN name text")
                    db.execute(
                        "GRANT UPDATE(name) ON accounting.customers TO scope_reader"
                    )
                    db.execute("GRANT INSERT ON accounting.accounts TO scope_reader")
                    db.execute(
                        "GRANT INSERT(company_id) ON accounting.cashbooks TO scope_reader"
                    )
                    for table in relations:
                        for mode in ("ENABLE", "FORCE"):
                            db.execute(
                                sql.SQL(
                                    "ALTER TABLE accounting.{} {} ROW LEVEL SECURITY"
                                ).format(sql.Identifier(table), sql.SQL(mode))
                            )

                    def verify_privileges(message=None):
                        db.execute("SET LOCAL ROLE scope_reader")
                        try:
                            _require_scope(db)
                            _require_runtime_privileges(db)
                        except PermissionError as exc:
                            assert message and str(exc) == message
                        else:
                            assert (
                                not message
                            ), "Unexpected effective privileges were accepted"
                        finally:
                            db.execute("RESET ROLE")

                    verify_privileges()
                    drift = (
                        "GRANT CREATE ON SCHEMA accounting TO scope_reader",
                        "GRANT UPDATE(role) ON accounting.memberships TO scope_reader",
                        "GRANT UPDATE ON accounting.customers TO scope_reader",
                        "GRANT UPDATE(name) ON accounting.customers TO scope_reader WITH GRANT OPTION",
                        "GRANT INSERT ON accounting.audit TO PUBLIC",
                        "GRANT DELETE ON accounting.revisions TO scope_reader",
                        "GRANT TRUNCATE ON accounting.accounts TO scope_reader",
                        "GRANT TRIGGER ON accounting.stock_moves TO scope_reader",
                        "GRANT REFERENCES(company_id) ON accounting.sales TO scope_reader",
                        "GRANT SELECT ON accounting.companies TO scope_reader WITH GRANT OPTION",
                        "ALTER TABLE accounting.memberships NO FORCE ROW LEVEL SECURITY",
                        "ALTER TABLE accounting.stock_layers DISABLE ROW LEVEL SECURITY",
                        "ALTER TABLE accounting.revisions ENABLE ROW LEVEL SECURITY",
                    )
                    for change in drift:
                        with db.transaction(force_rollback=True):
                            db.execute(change)
                            verify_privileges(
                                "Unexpected Accounting runtime privileges"
                            )
                    with db.transaction(force_rollback=True):
                        db.execute("DROP TABLE accounting.revisions")
                        verify_privileges("Missing Accounting runtime tables")
                    verify_privileges()
                    print(
                        len(drift),
                        "runtime permission changes and a missing table rejected before any rows",
                    )
                for table in relations:
                    insert = sql.SQL(
                        "INSERT INTO accounting.{}(company_id) VALUES(%s)"
                    ).format(sql.Identifier(table))
                    for key in (other, None):
                        with db.transaction(force_rollback=True):
                            db.execute(insert, (key,))
                            probe(False)
                            probe(False, company, "reviewer", "owner")
                for table in _COMPANY_TABLES:
                    db.execute(
                        sql.SQL("INSERT INTO accounting.{} VALUES (%s)").format(
                            sql.Identifier(table)
                        ),
                        (company,),
                    )
                probe(True, company, "reader", "viewer")
                probe(False)
                for actor, role, active in [
                    ("reader", "viewer", True),
                    ("other", "viewer", True),
                    ("reader", "clerk", True),
                    ("reader", "viewer", False),
                ]:
                    with db.transaction(force_rollback=True):
                        db.execute(
                            "INSERT INTO accounting.memberships VALUES (%s,%s,%s,%s)",
                            (company, actor, role, active),
                        )
                        probe(
                            actor == "reader" and role == "viewer" and active,
                            company,
                            "reader",
                            "viewer",
                        )
                db.execute("INSERT INTO accounting.audit VALUES(%s)", (company,))
                for role in ("viewer", "clerk", "admin", "approver", "owner"):
                    probe(
                        role in ("admin", "approver", "owner"), company, "reader", role
                    )
                print(
                    len(relations),
                    "synthetic tables passed scope, null, membership and audit checks",
                )
        finally:
            engine.dispose()


if __name__ == "__main__":
    run()
