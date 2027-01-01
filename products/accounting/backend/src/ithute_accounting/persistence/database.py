from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from ..configuration.settings import database

MIGRATIONS = Path(__file__).with_name("migrations")


def revisions():
    return [
        (p.name, sha256(p.read_bytes()).hexdigest())
        for p in sorted(MIGRATIONS.glob("*.sql"))
    ]


def verify(conn):
    rows = conn.execute(
        "SELECT revision, digest FROM accounting.revisions ORDER BY revision"
    )
    actual = [(r["revision"], r["digest"]) for r in rows]
    if not actual or actual != revisions()[: len(actual)]:
        raise ValueError("Unexpected Accounting migration history")
    return len(actual)


@contextmanager
def connect(url, *, maintenance=False, read_snapshot=False):
    raw = url.get_secret_value()
    database({"ACCOUNTING_DATABASE_URL": raw})
    conn = psycopg.connect(
        raw.replace("postgresql+psycopg://", "postgresql://", 1),
        connect_timeout=5,
        row_factory=dict_row,
    )
    # A deferred constraint can raise during psycopg's commit, before it closes
    # the connection. Keep transaction handling inside an unconditional close.
    with closing(conn), conn:
        if read_snapshot:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        conn.execute("SET LOCAL search_path = pg_catalog")
        role = conn.execute("""
            SELECT current_user = pg_get_userbyid(datdba) AS owner,
                   rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication
                   OR EXISTS (SELECT FROM pg_auth_members WHERE member = r.oid) AS elevated
            FROM pg_roles r, pg_database WHERE rolname = current_user AND datname = current_database()
        """).fetchone()
        if role["elevated"] or role["owner"] != maintenance:
            raise PermissionError(
                "Accounting requires separate unprivileged runtime and migration logins"
            )
        if not maintenance:
            if verify(conn) != len(revisions()):
                raise ValueError("Accounting migrations required")
            if conn.execute(
                "SELECT FROM accounting.revisions WHERE runtime<>current_user"
            ).fetchone():
                raise PermissionError("Unexpected Accounting runtime role")
        yield conn


class JournalDenied(Exception):
    """An explicitly rejected journal operation at the persistence boundary."""


class JournalConflict(Exception):
    """An explicitly conflicting journal operation at the persistence boundary."""


@contextmanager
def journal_errors():
    """Map only expected database rejections for the opt-in journal API.

    Wrap the entire transaction, including deferred commit errors. Existing
    ledger callers keep their native exception and transaction contracts.
    Unexpected database and connection failures deliberately propagate.
    """
    try:
        yield
    except psycopg.errors.InsufficientPrivilege:
        raise JournalDenied("Journal operation unavailable") from None
    except (psycopg.errors.CheckViolation, psycopg.errors.ForeignKeyViolation,
            psycopg.errors.UniqueViolation):
        raise JournalConflict("Journal operation conflicted") from None
