"""Offline company journal comparison under separate maintenance and runtime roles."""

from dataclasses import dataclass
from hashlib import sha256
import re
from uuid import UUID

from psycopg import sql

from ..access.membership import Scope
from ..companies.model import Company
from .chart_recovery import chart_index, inventory as chart_inventory
from .database import connect, revisions, verify
from .recovery import GrantReviewV1, _compare_active, require_owner_visibility
from .repository import authorize


@dataclass(frozen=True, repr=False)
class JournalReviewV1:
    company: UUID
    journals: int
    lines: int
    digest: str

    def validate(self, company):
        if (
            type(self.company) is not UUID
            or not self.company.int
            or self.company != company
            or type(self.journals) is not int
            or self.journals < 0
            or type(self.lines) is not int
            or not 2 * self.journals <= self.lines <= 500 * self.journals
            or type(self.digest) is not str
            or not re.fullmatch("[a-f0-9]{64}", self.digest)
        ):
            raise ValueError("Invalid journal evidence")


def _inventory(db, company):
    # Pin the PostgreSQL rendering used for dates inside jsonb. Compare only
    # like-version stores. No document, account or amount is returned.
    db.execute("SET LOCAL TIME ZONE 'UTC'")
    db.execute("SET LOCAL DateStyle = 'ISO, YMD'")
    if (
        db.execute(
            """
        SELECT 1 FROM accounting.journals j
        LEFT JOIN accounting.journal_lines l
          ON l.company_id=j.company_id AND l.journal_id=j.id
        WHERE j.company_id=%s GROUP BY j.id
        HAVING count(l.position) NOT BETWEEN 2 AND 500
            OR sum(l.debit_minor) <> sum(l.credit_minor)
            OR sum(l.debit_minor) <= 0
        LIMIT 1
    """,
            (company,),
        ).fetchone()
        or db.execute(
            """
        SELECT 1 FROM accounting.journal_lines l
        WHERE l.company_id=%s AND NOT EXISTS (
            SELECT FROM accounting.journals j
            WHERE j.company_id=l.company_id AND j.id=l.journal_id
        ) LIMIT 1
    """,
            (company,),
        ).fetchone()
    ):
        raise ValueError("Incomplete or unbalanced journal history")

    digest = sha256(b"ithute.accounting.journals.v1\0" + company.bytes)

    def measure(marker, query):
        count = 0
        with db.cursor(name="accounting_recovery") as cursor:
            cursor.itersize = 256
            cursor.execute(query, (company,))
            for row in cursor:
                encoded = row["payload"].encode("utf-8")
                digest.update(marker + len(encoded).to_bytes(8, "big"))
                digest.update(encoded)
                count += 1
        return count

    journals = measure(
        b"J",
        """
        SELECT to_jsonb(j)::text AS payload FROM accounting.journals j
        WHERE j.company_id=%s ORDER BY j.id
    """,
    )
    lines = measure(
        b"L",
        """
        SELECT to_jsonb(l)::text AS payload FROM accounting.journal_lines l
        WHERE l.company_id=%s ORDER BY l.journal_id,l.position
    """,
    )
    return JournalReviewV1(company, journals, lines, digest.hexdigest())


def review_journals(runtime_url, scope):
    """Measure one frozen company for separate, private review and retention."""
    if type(scope) is not Scope:
        raise ValueError("Expected Accounting scope")
    checked = Scope.model_validate(scope.model_dump())
    if not checked.company.id.int or checked != scope:
        raise ValueError("Invalid Accounting scope")
    with connect(runtime_url, read_snapshot=True) as db:
        if not authorize(db, checked):
            raise PermissionError("Company unavailable")
        return _inventory(db, checked.company.id)


def verify_journals(runtime_url, scope, approved):
    """Compare to an independently retained inventory, never a new local baseline."""
    if type(approved) is not JournalReviewV1 or type(scope) is not Scope:
        raise ValueError("Expected reviewed journal evidence")
    approved.validate(scope.company.id)
    actual = review_journals(runtime_url, scope)
    if actual != approved:
        raise ValueError("Restored journal history differs")
    return {"journals": actual.journals, "lines": actual.lines}


@dataclass(frozen=True, repr=False)
class CompanyBooksV1:
    company: Company
    history: JournalReviewV1


def _index(approved):
    if type(approved) is not tuple or not approved:
        raise ValueError("Immutable company evidence required")
    result = {}
    for item in approved:
        if (
            type(item) is not CompanyBooksV1
            or type(item.history) is not JournalReviewV1
            or type(item.company) is not Company
        ):
            raise ValueError("Invalid company evidence")
        company = Company.model_validate(item.company.model_dump())
        if company != item.company or company.id in result:
            raise ValueError("Ambiguous company evidence")
        item.history.validate(company.id)
        result[company.id] = item
    return result


def review_journal_portfolio(maintenance_url):
    """Capture every company, including those without a current runtime grant."""
    with connect(maintenance_url, maintenance=True, read_snapshot=True) as db:
        if verify(db) != len(revisions()):
            raise ValueError("Accounting migrations required")
        for relation in ("companies", "journals", "journal_lines"):
            require_owner_visibility(db, relation)
        if db.execute("""
            SELECT 1 FROM (
                SELECT company_id FROM accounting.journals
                UNION ALL SELECT company_id FROM accounting.journal_lines
            ) item WHERE NOT EXISTS (
                SELECT FROM accounting.companies c WHERE c.company_id=item.company_id
            ) LIMIT 1
        """).fetchone():
            raise ValueError("Ledger history outside company inventory")
        companies = db.execute("""
            SELECT company_id AS id,slug,name,currency,timezone
            FROM accounting.companies ORDER BY company_id
        """).fetchall()
        records = tuple(
            CompanyBooksV1(Company(**row), _inventory(db, row["id"]))
            for row in companies
        )
        _index(records)
        return records


def verify_journal_portfolio(maintenance_url, approved):
    """Compare all companies with independent evidence on a frozen restore."""
    expected = _index(approved)
    if _index(review_journal_portfolio(maintenance_url)) != expected:
        raise ValueError("Restored company portfolio differs")
    return dict(
        companies=len(expected),
        journals=sum(item.history.journals for item in approved),
        lines=sum(item.history.lines for item in approved),
    )


def classify_reader_gaps(maintenance_url, approved, grants):
    """Count only companies with no active grant, without changing access."""
    expected = _index(approved)
    if type(grants) is not GrantReviewV1:
        raise ValueError("Reviewed Accounting grants required")
    _, current = grants.index()
    with connect(maintenance_url, maintenance=True, read_snapshot=True) as db:
        if verify(db) != len(revisions()):
            raise ValueError("Accounting migrations required")
        require_owner_visibility(db, "companies")
        _compare_active(db, current)
        rows = db.execute("""
            SELECT c.company_id, count(m.subject) AS members, bool_or(m.active) AS active
            FROM accounting.companies c FULL JOIN accounting.memberships m
            ON m.company_id=c.company_id GROUP BY c.company_id
        """).fetchall()
    if {row["company_id"] for row in rows} != set(expected):
        raise ValueError("Company coverage differs")
    gaps = [row for row in rows if not row["active"]]
    empty = sum(row["members"] == 0 for row in gaps)
    return dict(no_memberships=empty, inactive_only=len(gaps) - empty)


# Fixed names only. Check the list against the shipped migrations in tests.
# Membership rows and the more restrictive audit table are handled separately.
_COMPANY_TABLES = (
    "companies",
    "accounts",
    "fiscal_years",
    "periods",
    "posting_rules",
    "journals",
    "journal_lines",
    "customers",
    "sales",
    "allocations",
    "suppliers",
    "purchases",
    "ap_allocations",
    "cashbooks",
    "cash_commands",
    "bank_statements",
    "bank_rows",
    "bank_matches",
    "warehouses",
    "locations",
    "products",
    "stock_moves",
    "stock_layers",
)

# Query as the reader, returning only a boolean. A missing selector must hide
# even malformed rows with a null company. Never trust filters on a report.
_OUTSIDE = sql.SQL(" OR ").join(
    sql.SQL(
        "EXISTS(SELECT FROM accounting.{} WHERE %(company)s::uuid IS NULL "
        "OR company_id IS DISTINCT FROM %(company)s)"
    ).format(sql.Identifier(table))
    for table in _COMPANY_TABLES
)
_CHECK_VISIBLE = sql.SQL("""
    SELECT {} OR EXISTS(
        SELECT FROM accounting.memberships
        WHERE %(company)s::uuid IS NULL OR company_id IS DISTINCT FROM %(company)s
           OR subject IS DISTINCT FROM %(subject)s::text OR active IS NOT TRUE
           OR role IS DISTINCT FROM %(role)s::text
    ) OR EXISTS(
        SELECT FROM accounting.audit
        WHERE %(company)s::uuid IS NULL OR company_id IS DISTINCT FROM %(company)s
           OR NOT %(may_audit)s::boolean
    ) AS escaped
""").format(_OUTSIDE)


def _require_scope(db, company=None, subject=None, role=None):
    access = dict(
        company=company,
        subject=subject,
        role=role,
        may_audit=role in ("owner", "admin", "approver"),
    )
    if db.execute(_CHECK_VISIBLE, access).fetchone()["escaped"] is not False:
        raise PermissionError("Runtime reader exceeded approved scope")


# The runtime grants in migrate.py permit direct edits to only these fields.
# Commands such as posting and reconciliation use restricted functions instead.
_INSERT_COLUMNS = {
    "accounts": None,
    "fiscal_years": None,
    "periods": {"company_id", "year_id", "year_starts", "year_ends", "starts", "ends"},
    "posting_rules": {
        "company_id",
        "source",
        "kind",
        "debit",
        "credit",
        "tax",
        "enabled",
    },
    "customers": {"company_id", "code", "name", "email"},
    "suppliers": {"company_id", "code", "name", "email"},
    "cashbooks": {"company_id", "account_id", "kind"},
    "warehouses": {"company_id", "code", "name"},
    "locations": {"company_id", "code", "name", "warehouse_id"},
    "products": {
        "company_id",
        "code",
        "name",
        "kind",
        "costing",
        "stock_account",
        "cogs_account",
        "variance_account",
        "reorder_level",
    },
}
_UPDATE_COLUMNS = {
    "periods": {"closed"},
    "customers": {"name", "email", "active"},
    "suppliers": {"name", "email", "active"},
}


def _require_runtime_privileges(db):
    """Reject excess effective privileges even where no rows could reveal them."""
    expected = {*_COMPANY_TABLES, "memberships", "audit", "revisions"}
    rows = db.execute(
        """
        SELECT c.relname,
            c.relkind='r' AND NOT c.relispartition
            AND NOT pg_has_role(c.relowner,'USAGE')
            AND NOT has_database_privilege(current_database(),'CREATE')
            AND NOT has_schema_privilege(n.oid,'CREATE')
            AND has_table_privilege(c.oid,'SELECT')
            AND NOT has_table_privilege(c.oid,'DELETE,TRUNCATE,TRIGGER')
            AND NOT has_any_column_privilege(c.oid,
                'REFERENCES,SELECT WITH GRANT OPTION,INSERT WITH GRANT OPTION,UPDATE WITH GRANT OPTION')
            AND CASE WHEN c.relname='revisions' THEN NOT c.relrowsecurity
                     ELSE c.relforcerowsecurity AND row_security_active(c.oid) END AS restricted,
            ARRAY(SELECT attname FROM pg_attribute
                  WHERE attrelid=c.oid AND attnum>0 AND NOT attisdropped
                    AND has_column_privilege(c.oid,attnum,'INSERT')) AS insertable,
            ARRAY(SELECT attname FROM pg_attribute
                  WHERE attrelid=c.oid AND attnum>0 AND NOT attisdropped
                    AND has_column_privilege(c.oid,attnum,'UPDATE')) AS updatable
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='accounting' AND c.relname::text=ANY(%s::text[])
        """,
        (sorted(expected),),
    )
    for row in rows:
        name = row["relname"]
        allowed = _INSERT_COLUMNS.get(name, set())
        if (
            row["restricted"] is not True
            or (allowed is not None and not set(row["insertable"]) <= allowed)
            or not set(row["updatable"]) <= _UPDATE_COLUMNS.get(name, set())
        ):
            raise PermissionError("Unexpected Accounting runtime privileges")
        expected.remove(name)
    if expected:
        raise PermissionError("Missing Accounting runtime tables")


# Restore contract for migrations 001-006. Use the runtime connection's
# pg_catalog-only search path so custom argument types stay schema qualified.
# Signature -> (result type, security definer, runtime EXECUTE).
# Trigger-only grants may be tightened where the migrations leave them public.
_ROUTINES = {
    "permitted(uuid, text[])": ("boolean", False, True),
    "submit(uuid, jsonb)": ("uuid", True, True),
    "decide(uuid, uuid, text)": ("void", True, True),
    "record_sale(uuid, jsonb)": ("uuid", True, True),
    "record_purchase(uuid, jsonb)": ("uuid", True, True),
    "request_cash(uuid, jsonb)": ("uuid", True, True),
    "import_statement(uuid, jsonb)": ("uuid", True, True),
    "match_bank(uuid, uuid, uuid, integer)": ("uuid", True, True),
    "unmatch_bank(uuid, uuid, text)": ("void", True, True),
    "move_stock(uuid, jsonb)": ("uuid", True, True),
    "open_period(uuid, date)": ("uuid", False, False),
    "post_purchase(uuid, uuid, text, date, text, accounting.posting_rules, bigint, bigint)": (
        "uuid",
        False,
        False,
    ),
    "receive_layer(uuid, uuid, uuid, text, bigint, bigint)": ("void", False, False),
    "apply_stock(uuid, jsonb, uuid, uuid)": ("uuid", False, False),
    "record_change()": ("trigger", True, False),
    "parent_exists()": ("trigger", False, None),
    "serialize_calendar()": ("trigger", False, None),
    "protect_sale()": ("trigger", True, None),
    "protect_purchase()": ("trigger", True, None),
    "require_purchase()": ("trigger", True, None),
    "check_physical_cash()": ("trigger", True, None),
    "stock_control()": ("trigger", True, False),
    "trade_stock()": ("trigger", True, False),
}


def _require_runtime_routines(db):
    """Check restored routine metadata without calling any accounting code."""
    rows = db.execute("""
        SELECT p.proname || '(' || oidvectortypes(p.proargtypes) || ')' AS signature,
            p.prorettype::regtype::text AS result, p.prosecdef AS definer,
            has_function_privilege(p.oid, 'EXECUTE') AS executable,
            p.prokind='f' AND NOT p.proretset AND p.pronargdefaults=0
            AND p.provariadic=0 AND p.proowner=n.nspowner
            AND p.proowner=(SELECT datdba FROM pg_database WHERE datname=current_database())
            AND NOT pg_has_role(p.proowner, 'USAGE')
            AND p.proconfig = ARRAY['search_path=pg_catalog']
            AND NOT has_function_privilege(p.oid, 'EXECUTE WITH GRANT OPTION')
            AND (p.prorettype='trigger'::regtype OR p.proname='permitted'
                 OR NOT EXISTS (
                    SELECT 1 FROM aclexplode(coalesce(p.proacl, acldefault('f',p.proowner)))
                    WHERE grantee=0 AND privilege_type='EXECUTE'
                 )) AS restricted
        FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
        WHERE n.nspname='accounting'
          -- Migration 001 installs btree_gist in this same schema. Exclude
          -- only actual extension members, never by a function name prefix.
          AND NOT EXISTS (
              SELECT 1 FROM pg_depend d JOIN pg_extension e ON d.refobjid=e.oid
              WHERE d.classid='pg_proc'::regclass AND d.objid=p.oid
                AND d.refclassid='pg_extension'::regclass AND d.deptype='e'
                AND e.extname='btree_gist' AND e.extnamespace=n.oid
          )
        """).fetchall()
    pending = _ROUTINES.copy()
    for row in rows:
        expected = pending.pop(row["signature"], None)
        if (
            expected is None
            or row["restricted"] is not True
            or row["result"] != expected[0]
            or row["definer"] is not expected[1]
            or (expected[2] is not None and row["executable"] is not expected[2])
        ):
            raise PermissionError("Unexpected Accounting runtime routine privileges")
    if pending:
        raise PermissionError("Missing Accounting runtime routines")


def verify_runtime_portfolio(runtime_url, approved, grants, *, charts=None):
    """Check every approved reader, plus revoked subjects, under runtime row security.

    Return the number of companies lacking a current grant separately. Never
    provision access to close a gap. Use verify_grants for the entire grant set.
    """
    expected = _index(approved)
    if type(grants) is not GrantReviewV1:
        raise ValueError("Reviewed Accounting grants required")
    reviewed = chart_index(charts) if charts is not None else None
    if reviewed is not None and (
        reviewed.keys() != expected.keys()
        or any(reviewed[cid].company != entry.company for cid, entry in expected.items())
    ):
        raise ValueError("Chart company coverage differs")
    captured, current = grants.index()
    covered = set()
    for scope in current.values():
        cid = scope.company.id
        if cid not in expected or scope.company != expected[cid].company:
            raise ValueError("Grant outside approved company portfolio")
        covered.add(cid)
    if not covered:
        raise ValueError("No approved runtime reader")
    with connect(runtime_url, read_snapshot=True) as db:
        _require_runtime_privileges(db)
        _require_runtime_routines(db)
        _require_scope(db)
        for key in sorted(captured.keys() - current.keys()):
            # authorize sets both transaction-local selectors even on denial.
            # A denied join can still leave rows visible via a separate policy.
            if authorize(db, captured[key]):
                raise PermissionError("Revoked Accounting reader retained access")
            _require_scope(db)
        for key in sorted(current):
            scope = current[key]
            cid = scope.company.id
            if not authorize(db, scope):
                raise PermissionError("Company unavailable")
            _require_scope(db, cid, scope.subject, scope.grant.role)
            if _inventory(db, cid) != expected[cid].history:
                raise ValueError("Runtime journal visibility differs")
            if reviewed is not None and chart_inventory(db, scope.company) != reviewed[cid]:
                raise ValueError("Runtime chart visibility differs")
    return dict(verified=len(covered), without_reader=len(expected) - len(covered))
