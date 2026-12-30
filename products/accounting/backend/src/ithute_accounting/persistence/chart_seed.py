"""Explicit v1 import for a reviewed flat chart in a fresh offline company.

The caller supplies an already open maintenance transaction and retains the
commit decision. There is no startup path, command or account provisioning.
"""

from dataclasses import dataclass
from uuid import UUID

from psycopg import sql
from psycopg.pq import TransactionStatus

from ..companies.model import Company
from .chart_recovery import ChartReviewV1, _measure, chart_index
from .database import revisions, verify
from .journal_recovery import _COMPANY_TABLES
from .models import ChartEntry


@dataclass(frozen=True, repr=False)
class ChartSeedV1:
    company: Company
    entries: tuple[ChartEntry, ...]

    def review(self):
        if (
            type(self.company) is not Company
            or type(self.entries) is not tuple
            or not self.entries
            or any(
                type(entry) is not ChartEntry or entry.parent_id is not None
                for entry in self.entries
            )
        ):
            raise ValueError("Expected a complete flat chart")
        result = _measure(self.company, (entry.model_dump() for entry in self.entries))
        chart_index((result,))
        return result


_TABLES = tuple(sorted((*_COMPANY_TABLES, "memberships", "audit")))


def _lock(db, company, apply):
    mode = sql.SQL("SHARE ROW EXCLUSIVE") if apply else sql.SQL("ACCESS SHARE")
    names = sql.SQL(", ").join(
        sql.SQL("ONLY {}").format(sql.Identifier("accounting", t))
        for t in (*_TABLES, "revisions")
    )
    db.execute(sql.SQL("LOCK TABLE {} IN {} MODE").format(names, mode))
    if verify(db) != len(revisions()):
        raise ValueError("Complete Accounting migration history required")
    # A missing, filtered or inherited dependency cannot prove an empty company.
    rows = db.execute("""
        SELECT c.relname AS name, c.relkind='r' AND NOT c.relispartition
            AND NOT c.relhasrules AND c.relrowsecurity AND c.relforcerowsecurity
            AND pg_get_userbyid(c.relowner)=current_user
            AND NOT EXISTS (SELECT FROM pg_inherits WHERE inhparent=c.oid OR inhrelid=c.oid)
            AND EXISTS (SELECT FROM pg_policy p WHERE p.polrelid=c.oid AND p.polname='maintenance'
                AND p.polroles=ARRAY[c.relowner] AND p.polpermissive AND p.polcmd='*'
                AND pg_get_expr(p.polqual,c.oid)='true' AND pg_get_expr(p.polwithcheck,c.oid)='true')
            AND NOT EXISTS (SELECT FROM pg_policy WHERE polrelid=c.oid AND NOT polpermissive)
            AS visible
        FROM pg_class c WHERE c.relnamespace='accounting'::regnamespace
            AND c.relkind IN ('r','p','v','m','f') AND c.relname<>'revisions'
    """).fetchall()
    if {r["name"] for r in rows} != set(_TABLES) or not all(r["visible"] for r in rows):
        raise ValueError("Unexpected or filtered Accounting target")
    actual = db.execute(
        """
        SELECT company_id AS id, slug, name, currency, timezone
        FROM accounting.companies WHERE company_id=%s
    """,
        (company.id,),
    ).fetchall()
    if actual != [company.model_dump()]:
        raise ValueError("Unapproved Accounting company")
    dependencies = sql.SQL(" OR ").join(
        sql.SQL("EXISTS(SELECT FROM {} WHERE company_id=%(company)s)").format(
            sql.Identifier("accounting", table)
        )
        for table in _TABLES
        if table not in ("companies", "accounts", "audit")
    )
    if db.execute(
        sql.SQL("SELECT {} AS used").format(dependencies), {"company": company.id}
    ).fetchone()["used"]:
        raise ValueError("Company already has members or business records")


def _matches(db, batch, actor):
    if db.execute(
        """
        SELECT 1 FROM accounting.accounts
        WHERE company_id<>%s AND id=ANY(%s::uuid[])
        UNION ALL
        SELECT 1 FROM accounting.audit WHERE company_id<>%s AND actor=%s
        LIMIT 1
    """,
        (
            batch.company.id,
            [entry.id for entry in batch.entries],
            batch.company.id,
            actor,
        ),
    ).fetchone():
        raise ValueError("Chart reference belongs to another company")
    rows = db.execute(
        """
        SELECT * FROM accounting.accounts WHERE company_id=%s ORDER BY id
    """,
        (batch.company.id,),
    ).fetchall()
    events = db.execute(
        """
        SELECT state, actor=%s AND db_actor=current_user AND operation='INSERT'
               AND entity='accounts' AS valid
        FROM accounting.audit WHERE company_id=%s AND entity<>'companies'
        ORDER BY seq
    """,
        (actor, batch.company.id),
    ).fetchall()
    if not rows and not events:
        return False
    if (
        rows != [entry.model_dump() for entry in batch.entries]
        or any(event["valid"] is not True for event in events)
        or [event["state"] for event in events]
        != [entry.model_dump(mode="json") for entry in batch.entries]
    ):
        raise ValueError("Existing chart or audit conflicts with approval")
    return True


def stage(db, batch, approved, review_id, *, apply=False):
    if (
        type(apply) is not bool
        or type(batch) is not ChartSeedV1
        or type(approved) is not ChartReviewV1
        or type(review_id) is not UUID
        or not review_id.int
        or batch.review() != approved
    ):
        raise ValueError("Reviewed chart and independent review reference required")
    chart_index((approved,))
    if db.autocommit or db.info.transaction_status != TransactionStatus.INTRANS:
        raise ValueError("Caller-owned Accounting transaction required")
    actor = "chart.v1." + review_id.hex
    with db.transaction():
        context = db.execute("""
            SELECT current_setting('lock_timeout') AS timeout,
                   current_setting('accounting.subject', true) AS subject,
                   current_user=session_user AND current_user=pg_get_userbyid(d.datdba)
                   AND NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreaterole
                            OR r.rolcreatedb OR r.rolreplication)
                   AND NOT EXISTS (SELECT FROM pg_auth_members WHERE member=r.oid)
                   AND current_setting('transaction_isolation')='read committed'
                   AND current_setting('search_path')='pg_catalog' AS allowed
            FROM pg_database d, pg_roles r WHERE d.datname=current_database()
                AND r.rolname=current_user
        """).fetchone()
        if not context or context["allowed"] is not True or context["subject"]:
            raise PermissionError("Isolated Accounting maintenance session required")
        lock_ms = db.execute(
            "SELECT setting::int AS ms FROM pg_settings WHERE name='lock_timeout'"
        ).fetchone()["ms"]
        if not 0 < lock_ms <= 5000:
            db.execute("SET LOCAL lock_timeout = '5s'")
        _lock(db, batch.company, apply)
        found = _matches(db, batch, actor)
        if apply and not found:
            db.execute("SELECT set_config('accounting.subject', %s, true)", (actor,))
            for entry in batch.entries:
                db.execute(
                    """
                    INSERT INTO accounting.accounts (company_id,id,code,name,kind)
                    VALUES (%(company_id)s,%(id)s,%(code)s,%(name)s,%(kind)s)
                """,
                    entry.model_dump(),
                )
            if not _matches(db, batch, actor):
                raise ValueError("Incomplete chart import")
            db.execute("SELECT set_config('accounting.subject', '', true)")
        db.execute("SELECT set_config('lock_timeout', %s, true)", (context["timeout"],))
    count = len(batch.entries)
    return dict(
        source=count,
        matching=count if found else 0,
        inserted=count if apply and not found else 0,
    )
