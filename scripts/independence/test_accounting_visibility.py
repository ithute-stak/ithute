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
