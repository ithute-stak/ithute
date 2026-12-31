#!/usr/bin/env bash
# Local-only cluster. Never use inherited server coordinates or application URLs.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'if [ -f "$work/db/postmaster.pid" ]; then pg_ctl -D "$work/db" -m fast -w stop; fi; rm -rf -- "$work"' EXIT
unset PGSERVICE PGSERVICEFILE PGHOSTADDR PGOPTIONS PGDATABASE PGPASSFILE
export PGHOST=127.0.0.1 PGUSER=regression PGPORT=55457
PGPASSWORD=$(python -c "import secrets; print(secrets.token_hex(32))")
export PGPASSWORD
printf "%s\n" "$PGPASSWORD" >"$work/pw"
initdb -D "$work/db" -U regression --auth=scram-sha-256 --pwfile="$work/pw" --locale=C -E UTF8 >/dev/null
pg_ctl -D "$work/db" -o "-h 127.0.0.1 -p $PGPORT -c unix_socket_directories=''" -l "$work/log" -w start || { cat "$work/log"; exit 1; }
psql -X -v ON_ERROR_STOP=1 -d postgres <<'SQL'
\getenv pw PGPASSWORD
CREATE ROLE books_owner LOGIN PASSWORD :'pw';
CREATE ROLE books_api LOGIN PASSWORD :'pw';
SQL
createdb -O books_owner books_tmp
createdb -O books_owner rollback_tmp
createdb -O books_owner other_tmp
psql -X -v ON_ERROR_STOP=1 -d other_tmp -c 'CREATE TABLE unrelated (id integer)'
export ACCOUNTING_TEST_CLUSTER="$work"
python -m unittest discover -s tests -v

# Add two synthetic grants to the same posted company used by the statement check.
# One is revoked before capture. Revoke the other only in the restored copy.
RECOVERY_SUBJECT=$(python -c 'from uuid import uuid4; print("restore-" + uuid4().hex)')
export RECOVERY_SUBJECT
psql -X -q -v ON_ERROR_STOP=1 -d books_tmp -v fixture="$RECOVERY_SUBJECT" <<'SQL'
WITH sample AS (
  SELECT m.company_id
  FROM accounting.memberships m
  JOIN accounting.journals j USING (company_id)
  WHERE m.active AND m.role='viewer' AND j.status='posted'
  GROUP BY m.company_id, m.subject
  ORDER BY count(*) DESC, m.company_id, m.subject LIMIT 1
)
INSERT INTO accounting.memberships(company_id, subject, role)
SELECT company_id, :'fixture' || '-' || r, r
FROM sample CROSS JOIN (VALUES ('clerk'), ('viewer')) roles(r);
UPDATE accounting.memberships SET active=false WHERE subject=:'fixture' || '-viewer';
SQL

# Rehearse recovery of the same synthetic accounting records in a separate database.
snapshot_books() {
  psql -X -qAt -v ON_ERROR_STOP=1 -d "$1" <<'SQL'
SELECT format(
  'SELECT %L, count(*), jsonb_agg(to_jsonb(r) ORDER BY to_jsonb(r)::text) FROM accounting.%I r',
  tablename, tablename
) FROM pg_tables WHERE schemaname='accounting' ORDER BY tablename
\gexec
SQL
}
snapshot_books books_tmp >"$work/before"
grep -Eq '^revisions\|[1-9]' "$work/before"
pg_dump -Fc -f "$work/books.dump" books_tmp
createdb -O books_owner recovery_tmp
pg_restore --exit-on-error --single-transaction -d recovery_tmp "$work/books.dump"
snapshot_books recovery_tmp >"$work/after"
cmp "$work/before" "$work/after"
echo "Accounting restore matched every synthetic accounting table"

# Database ACLs are separate from the archive restored without --create.
psql -X -q -v ON_ERROR_STOP=1 -d postgres <<'SQL'
REVOKE ALL ON DATABASE recovery_tmp FROM PUBLIC;
GRANT CONNECT ON DATABASE recovery_tmp TO books_api;
SQL
scope=$(psql -X -qAt -v ON_ERROR_STOP=1 -d recovery_tmp -c \
  "SELECT company_id, subject FROM accounting.memberships WHERE active AND role='viewer' ORDER BY company_id LIMIT 1")
IFS='|' read -r company member <<< "$scope"
test -n "$company" && test -n "$member"
psql -X -q -U books_api -v ON_ERROR_STOP=1 -d recovery_tmp \
  -v company="$company" -v member="$member" <<'SQL'
BEGIN READ ONLY;
DO $$
BEGIN
  IF current_user <> 'books_api'
    OR has_database_privilege(current_database(), 'CREATE')
    OR has_schema_privilege('accounting', 'CREATE')
    OR has_table_privilege('accounting.memberships', 'UPDATE')
    OR NOT row_security_active('accounting.companies')
    OR NOT row_security_active('accounting.memberships')
    OR EXISTS (SELECT FROM accounting.companies)
    OR EXISTS (SELECT FROM accounting.memberships)
    OR NOT EXISTS (SELECT FROM accounting.revisions WHERE runtime=current_user)
  THEN RAISE EXCEPTION 'Unexpected unscoped access after restore';
  END IF;
END $$;
SET LOCAL accounting.company = :'company';
SET LOCAL accounting.subject = :'member';
DO $$
BEGIN
  IF (SELECT count(*) FROM accounting.companies) <> 1
    OR (SELECT count(*) FROM accounting.memberships) <> 1
    OR NOT EXISTS (SELECT FROM accounting.companies WHERE company_id=current_setting('accounting.company')::uuid)
    OR NOT EXISTS (SELECT FROM accounting.memberships WHERE subject=current_setting('accounting.subject') AND role='viewer')
    OR EXISTS (SELECT FROM accounting.audit)
  THEN RAISE EXCEPTION 'Restored viewer scope differs';
  END IF;
END $$;
ROLLBACK;
DO $$
BEGIN
  IF EXISTS (SELECT FROM accounting.companies) OR EXISTS (SELECT FROM accounting.memberships)
  THEN RAISE EXCEPTION 'Restored viewer scope escaped transaction';
  END IF;
END $$;
SQL
echo "Accounting restored runtime privileges and viewer isolation passed"

# Read the same nonempty posted period through the restricted runtime on each side.
python - <<'PY'
import os

import psycopg
from psycopg.rows import dict_row

from ithute_accounting.access.membership import Grant, Scope
from ithute_accounting.companies.model import Company
from ithute_accounting.configuration.settings import database
from ithute_accounting.persistence.models import Dates
from ithute_accounting.persistence.repository import transaction

if not __debug__ or not os.path.isfile(os.path.join(os.environ["ACCOUNTING_TEST_CLUSTER"], "db/postmaster.pid")):
    raise RuntimeError("Disposable Accounting cluster required")
with psycopg.connect(dbname="books_tmp", row_factory=dict_row) as admin:
    sample = admin.execute("""
        SELECT c.company_id AS id,c.slug,c.name,c.currency,c.timezone,m.subject,
               min(j.posted_on) AS starts, max(j.posted_on) AS ends
        FROM accounting.companies c
        JOIN accounting.memberships m ON m.company_id=c.company_id
        JOIN accounting.journals j ON j.company_id=c.company_id
        WHERE m.active AND m.role='viewer' AND j.status='posted'
        GROUP BY c.company_id,c.slug,c.name,c.currency,c.timezone,m.subject
        ORDER BY count(*) DESC, c.company_id, m.subject LIMIT 1
    """).fetchone()
    assert sample
    other = admin.execute("""
        SELECT company_id AS id, slug, name, currency, timezone
        FROM accounting.companies WHERE company_id<>%s ORDER BY company_id LIMIT 1
    """, (sample["id"],)).fetchone()
    assert other
dates = Dates(starts=sample.pop("starts"), ends=sample.pop("ends"))
subject = sample.pop("subject")
company = Company(**sample)
scope = Scope(company=company, subject=subject, grant=Grant(company_id=company.id,role="viewer"))

def read(name, access=scope):
    url = database({"ACCOUNTING_DATABASE_URL":
        f"postgresql://books_api@127.0.0.1:{os.environ['PGPORT']}/{name}"})
    with transaction(url, access) as books:
        reports = books.ledger.reports
        result = reports.statements(dates, company.currency)
        expected = {**reports.income_statement(dates), **reports.balance_sheet(dates.ends)}
        assert all(result[k]==str(v) for k,v in expected.items())
        assert reports.trial_balance(dates.ends)
        assert books.audit() == []
        return result

expected = read("books_tmp")
assert expected == read("recovery_tmp")
print("Restricted viewer statement totals and company scope matched after restore")

def fixture(suffix, role, target=company):
    return Scope(
        company=target, subject=os.environ["RECOVERY_SUBJECT"] + "-" + suffix,
        grant=Grant(company_id=target.id, role=role),
    )

def denied(name, access):
    try:
        read(name, access)
    except PermissionError as error:
        assert str(error) == "Company unavailable"
    else:
        raise AssertionError("Unexpected access through stale or mismatched grant")

clerk = fixture("clerk", "clerk")
revoked = fixture("viewer", "viewer")
for name in ("books_tmp", "recovery_tmp"):
    with psycopg.connect(dbname=name) as admin:
        assert admin.execute("""
            SELECT role, active FROM accounting.memberships
            WHERE company_id=%s AND subject=%s
        """, (company.id, revoked.subject)).fetchone() == ("viewer", False)
    assert read(name, clerk) == expected
    denied(name, revoked)
    denied(name, fixture("clerk", "owner"))
    denied(name, fixture("clerk", "clerk", Company(**other)))

# Build the expected active set from the separate synthetic source. No
# membership data is logged or exported. Only the restored owner can enumerate.
from ithute_accounting.persistence.recovery import (
    GrantReviewV1, verify_grant_inventory, verify_grants,
)

with psycopg.connect(dbname="books_tmp", row_factory=dict_row) as admin:
    admin.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    active = tuple(
        Scope(
            company=Company(id=r["company_id"], slug=r["slug"], name=r["name"],
                            currency=r["currency"], timezone=r["timezone"]),
            subject=r["subject"],
            grant=Grant(company_id=r["company_id"], role=r["role"]),
        )
        for r in admin.execute("""
            SELECT c.company_id,c.slug,c.name,c.currency,c.timezone,m.subject,m.role
            FROM accounting.memberships m
            JOIN accounting.companies c USING(company_id) WHERE m.active
        """)
    )
assert clerk in active and revoked not in active
remaining = tuple(item for item in active if item != clerk)
restored_owner = database({"ACCOUNTING_DATABASE_URL":
    f"postgresql://books_owner@127.0.0.1:{os.environ['PGPORT']}/recovery_tmp"})
restored_api = database({"ACCOUNTING_DATABASE_URL":
    f"postgresql://books_api@127.0.0.1:{os.environ['PGPORT']}/recovery_tmp"})
from dataclasses import replace
from ithute_accounting.persistence.journal_recovery import review_journals, verify_journals

source_api = database({"ACCOUNTING_DATABASE_URL":
    f"postgresql://books_api@127.0.0.1:{os.environ['PGPORT']}/books_tmp"})
baseline = review_journals(source_api, scope)
assert baseline.journals > 0 and baseline.lines >= 2 * baseline.journals
counts = verify_journals(restored_api, scope, baseline)
assert counts == verify_journals(restored_api, clerk, baseline)
try:
    verify_journals(restored_api, scope, replace(baseline, digest="0"*64))
except ValueError as exc:
    assert str(exc) == "Restored journal history differs"
else:
    raise AssertionError("Unmatched journal digest accepted")
approved = GrantReviewV1(active, active)
from ithute_accounting.persistence.journal_recovery import (
    classify_reader_gaps, review_journal_portfolio, verify_journal_portfolio, verify_runtime_portfolio,
)

source_owner = database({"ACCOUNTING_DATABASE_URL":
    f"postgresql://books_owner@127.0.0.1:{os.environ['PGPORT']}/books_tmp"})
# Rebuild the synthetic approval only from the original disposable books.
# An actual import requires the independently retained approval.
from uuid import UUID
from ithute_accounting.persistence.database import connect
from ithute_accounting.persistence.chart_seed import ChartSeedV1, stage
from ithute_accounting.persistence.models import ChartEntry
with connect(source_owner, maintenance=True, read_snapshot=True) as source:
    samples = source.execute("""
        SELECT DISTINCT company_id,actor FROM accounting.audit
        WHERE entity='accounts' AND actor LIKE 'chart.v1.%'
    """).fetchall()
    assert len(samples) == 1
    sample_id = samples[0]["company_id"]
    review_id = UUID(hex=samples[0]["actor"].removeprefix("chart.v1."))
    seeded_company = Company(**source.execute("""
        SELECT company_id AS id,slug,name,currency,timezone
        FROM accounting.companies WHERE company_id=%s
    """, (sample_id,)).fetchone())
    batch = ChartSeedV1(seeded_company, tuple(ChartEntry(**row) for row in source.execute(
        "SELECT * FROM accounting.accounts WHERE company_id=%s ORDER BY id", (sample_id,)
    )))
with connect(restored_owner, maintenance=True) as destination:
    assert stage(destination, batch, batch.review(), review_id, apply=True) == dict(
        source=2, matching=2, inserted=0)
print("Offline chart seed replay matched two restored accounts and audit entries")
portfolio = review_journal_portfolio(source_owner)
assert len(portfolio) >= 2
totals = verify_journal_portfolio(restored_owner, portfolio)
assert totals["companies"] == len(portfolio)
assert totals["journals"] >= baseline.journals and totals["lines"] >= baseline.lines
try:
    verify_journal_portfolio(restored_owner, portfolio[:-1])
except ValueError as exc:
    assert str(exc) == "Restored company portfolio differs"
else:
    raise AssertionError("Incomplete company evidence accepted")
from time import perf_counter
gaps = classify_reader_gaps(source_owner, portfolio, approved)
assert classify_reader_gaps(restored_owner, portfolio, approved) == gaps
assert gaps["inactive_only"] > 0 and gaps["no_memberships"] > 0
from ithute_accounting.persistence.chart_recovery import review_charts, verify_charts
charts = review_charts(source_owner)
chart_counts = verify_charts(restored_owner, charts)
assert chart_counts["companies"] == len(portfolio) and chart_counts["accounts"] > 0
started = perf_counter()
coverage = verify_runtime_portfolio(restored_api, portfolio, approved, charts=charts)
print("Accounting reader exclusions", gaps, "runtime ms", round((perf_counter()-started)*1000))
assert sum(gaps.values()) == coverage["without_reader"]
assert coverage["verified"] == len({s.company.id for s in active})
assert coverage["verified"] + coverage["without_reader"] == len(portfolio)
print("Accounting portfolio", totals, coverage)

# Measure complete, independently restored statements using the same
# actual restricted role and every active grant on posted companies.
# Denied cases are mixed into each lane, not excluded from timing.
from runpy import run_path
measurement = run_path("tests/measure_restored_statements.py")
Case = measurement["Case"]
measure = measurement["measure"]
measure(source_api, restored_api, source_owner, active, (
    Case(revoked, dates, denied=True),
    Case(fixture("clerk", "owner"), dates, denied=True),
    Case(fixture("clerk", "clerk", Company(**other)), dates, denied=True),
))

# Only this disposable restore gets temporary privilege changes. Verify the
# actual runtime login, even if no protected data is currently visible.
for change, undo in (
    ("GRANT CREATE ON DATABASE recovery_tmp TO books_api",
     "REVOKE CREATE ON DATABASE recovery_tmp FROM books_api"),
    ("GRANT UPDATE(active) ON accounting.memberships TO books_api",
     "REVOKE UPDATE(active) ON accounting.memberships FROM books_api"),
    ("GRANT UPDATE(company_id) ON accounting.customers TO books_api",
     "REVOKE UPDATE(company_id) ON accounting.customers FROM books_api"),
    ("GRANT INSERT ON accounting.audit TO PUBLIC",
     "REVOKE INSERT ON accounting.audit FROM PUBLIC"),
    ("ALTER TABLE accounting.stock_layers NO FORCE ROW LEVEL SECURITY",
     "ALTER TABLE accounting.stock_layers FORCE ROW LEVEL SECURITY"),
):
    with psycopg.connect(dbname="recovery_tmp") as admin:
        admin.execute(change)
    try:
        try:
            verify_runtime_portfolio(restored_api, portfolio, approved, charts=charts)
        except PermissionError as exc:
            assert str(exc) == "Unexpected Accounting runtime privileges"
        else:
            raise AssertionError("Unexpected restored runtime privileges accepted")
    finally:
        with psycopg.connect(dbname="recovery_tmp") as admin:
            admin.execute(undo)
assert verify_runtime_portfolio(restored_api, portfolio, approved, charts=charts) == coverage
print("Accounting restored runtime rejected five privilege changes and reverified coverage")

# Mutate only the restored disposable database. The verifier must detect ACL
# changes even when effective EXECUTE stays true through a direct grant.
for change, undo in (
    ("GRANT EXECUTE ON FUNCTION accounting.open_period(uuid,date) TO books_api",
     "REVOKE EXECUTE ON FUNCTION accounting.open_period(uuid,date) FROM books_api"),
    ("GRANT EXECUTE ON FUNCTION accounting.submit(uuid,jsonb) TO PUBLIC",
     "REVOKE EXECUTE ON FUNCTION accounting.submit(uuid,jsonb) FROM PUBLIC"),
    ("GRANT EXECUTE ON FUNCTION accounting.move_stock(uuid,jsonb) TO books_api WITH GRANT OPTION",
     "REVOKE GRANT OPTION FOR EXECUTE ON FUNCTION accounting.move_stock(uuid,jsonb) FROM books_api"),
    ("REVOKE EXECUTE ON FUNCTION accounting.record_sale(uuid,jsonb) FROM books_api",
     "GRANT EXECUTE ON FUNCTION accounting.record_sale(uuid,jsonb) TO books_api"),
    ("ALTER FUNCTION accounting.decide(uuid,uuid,text) SECURITY INVOKER",
     "ALTER FUNCTION accounting.decide(uuid,uuid,text) SECURITY DEFINER"),
    ("ALTER FUNCTION accounting.request_cash(uuid,jsonb) RESET search_path",
     "ALTER FUNCTION accounting.request_cash(uuid,jsonb) SET search_path=pg_catalog"),
    ("CREATE FUNCTION accounting.submit(uuid) RETURNS uuid LANGUAGE sql AS 'SELECT $1'",
     "DROP FUNCTION accounting.submit(uuid)"),
):
    with psycopg.connect(dbname="recovery_tmp") as admin:
        admin.execute(change)
    try:
        try:
            verify_runtime_portfolio(restored_api, portfolio, approved, charts=charts)
        except PermissionError as exc:
            assert str(exc) == "Unexpected Accounting runtime routine privileges"
        else:
            raise AssertionError("Restored routine drift accepted")
    finally:
        with psycopg.connect(dbname="recovery_tmp") as admin:
            admin.execute(undo)
assert verify_runtime_portfolio(restored_api, portfolio, approved, charts=charts) == coverage
print("Accounting rejected seven restored routine changes and reverified coverage")

# The clerk can still read journal lines if an accounts policy silently
# conceals their chart. The owner check also rejects any restrictive policy.
from psycopg import sql
with psycopg.connect(dbname="recovery_tmp") as admin:
    admin.execute(sql.SQL("""
        CREATE POLICY synthetic_missing_chart ON accounting.accounts
        AS RESTRICTIVE FOR SELECT TO books_api
        USING (current_setting('accounting.subject', true) IS DISTINCT FROM {})
    """).format(sql.Literal(clerk.subject)))
def reject_hidden_chart():
    try:
        verify_runtime_portfolio(restored_api, portfolio, approved, charts=charts)
    except ValueError as exc:
        assert str(exc) == "Journal line without a visible account"
    else:
        raise AssertionError("Hidden clerk chart was accepted")

try:
    try:
        verify_charts(restored_owner, charts)
    except ValueError as exc:
        assert str(exc) == "Incomplete Accounting inventory visibility"
    else:
        raise AssertionError("Restrictive policy passed maintenance verification")
    reject_hidden_chart()
finally:
    with psycopg.connect(dbname="recovery_tmp") as admin:
        admin.execute("DROP POLICY synthetic_missing_chart ON accounting.accounts")
# Reproduce a bad runtime selector without a restrictive policy. Preserve
# the original policy expression from the disposable database verbatim.
with psycopg.connect(dbname="recovery_tmp") as admin:
    original = admin.execute("""
        SELECT pg_get_expr(polqual,polrelid) FROM pg_policy
        WHERE polrelid='accounting.accounts'::regclass AND polname='scoped_read'
    """).fetchone()[0]
    admin.execute(sql.SQL("""
        ALTER POLICY scoped_read ON accounting.accounts
        USING (({}) AND current_setting('accounting.subject', true) IS DISTINCT FROM {})
    """).format(sql.SQL(original), sql.Literal(clerk.subject)))
try:
    assert verify_charts(restored_owner, charts) == chart_counts
    reject_hidden_chart()
finally:
    with psycopg.connect(dbname="recovery_tmp") as admin:
        admin.execute(sql.SQL("ALTER POLICY scoped_read ON accounting.accounts USING ({})").format(
            sql.SQL(original)))
assert verify_charts(restored_owner, charts) == chart_counts
assert verify_runtime_portfolio(restored_api, portfolio, approved, charts=charts) == coverage
print("Accounting restored charts and missing clerk account rejection", chart_counts)

# A permissive policy can expose lines only after a reader selects a company.
# Exercise that fault in the disposable restored copy and remove it afterwards.
with psycopg.connect(dbname="recovery_tmp") as admin:
    admin.execute("""
        CREATE POLICY synthetic_scope_leak ON accounting.journal_lines
        FOR SELECT TO books_api USING (nullif(current_setting('accounting.company', true),'') IS NOT NULL)
    """)
try:
    try:
        verify_runtime_portfolio(restored_api, portfolio, approved)
    except PermissionError as exc:
        assert str(exc) == "Runtime reader exceeded approved scope"
    else:
        raise AssertionError("Overly broad scoped journal visibility accepted")
finally:
    with psycopg.connect(dbname="recovery_tmp") as admin:
        admin.execute("DROP POLICY synthetic_scope_leak ON accounting.journal_lines")
assert verify_runtime_portfolio(restored_api, portfolio, approved) == coverage
assert verify_grant_inventory(restored_owner, approved) == {"active": len(active)}
try:
    verify_grant_inventory(restored_api, approved)
except PermissionError:
    pass
else:
    raise AssertionError("Runtime allowed to inventory all companies")
omitted = GrantReviewV1(remaining, remaining)
assert verify_grants(restored_api, omitted)["active"] == len(remaining)
try:
    verify_grant_inventory(restored_owner, omitted)
except ValueError as exc:
    assert str(exc) == "Unexpected active Accounting grant"
else:
    raise AssertionError("Unlisted active grant accepted")

# Exercise the actual restricted login, including a same-company role violation.
# These policies exist only on this script's synthetic restored database.
from psycopg import sql
for relation, predicate in (
    ("accounts", sql.SQL("true")),
    ("audit", sql.SQL("current_setting('accounting.subject', true) = {} AND company_id = {}").format(
        sql.Literal(clerk.subject), sql.Literal(company.id))),
):
    table = sql.Identifier("accounting", relation)
    with psycopg.connect(dbname="recovery_tmp") as admin:
        assert admin.execute(sql.SQL("SELECT 1 FROM {} WHERE company_id=%s LIMIT 1").format(table),
                             (company.id,)).fetchone()
        admin.execute(sql.SQL("CREATE POLICY synthetic_visibility ON {} FOR SELECT TO books_api USING ({})")
                      .format(table, predicate))
    try:
        try:
            verify_runtime_portfolio(restored_api, portfolio, approved)
        except PermissionError as exc:
            assert str(exc) == "Runtime reader exceeded approved scope"
        else:
            raise AssertionError("Restored runtime visibility exceeded role on " + relation)
    finally:
        with psycopg.connect(dbname="recovery_tmp") as admin:
            admin.execute(sql.SQL("DROP POLICY synthetic_visibility ON {}").format(table))
assert verify_runtime_portfolio(restored_api, portfolio, approved) == coverage
print("Unscoped account and same-company clerk audit exposure rejected")

with psycopg.connect(dbname="recovery_tmp") as admin:
    changed = admin.execute("""
        UPDATE accounting.memberships SET active=false
        WHERE company_id=%s AND subject=%s AND role='clerk' AND active
    """, (company.id, clerk.subject))
    assert changed.rowcount == 1
denied("recovery_tmp", clerk)
try:
    verify_journals(restored_api, clerk, baseline)
except PermissionError:
    pass
else:
    raise AssertionError("Revoked grant retained journal access")
assert counts == verify_journals(restored_api, scope, baseline)
print("Restored Accounting journal evidence and revoked clerk checks passed")
updated = GrantReviewV1(active, remaining)
assert verify_runtime_portfolio(restored_api, portfolio, updated) == coverage
# The retired grant remains inactive. Exercise a separate, subject-specific
# SELECT policy that exposes lines despite a denied membership join.
with psycopg.connect(dbname="recovery_tmp") as admin:
    admin.execute(sql.SQL("""
        CREATE POLICY synthetic_former_reader ON accounting.journal_lines
        FOR SELECT TO books_api USING (current_setting('accounting.subject', true) = {})
    """).format(sql.Literal(clerk.subject)))
try:
    try:
        verify_runtime_portfolio(restored_api, portfolio, updated)
    except PermissionError as exc:
        assert str(exc) == "Runtime reader exceeded approved scope"
    else:
        raise AssertionError("Revoked reader still sees journal lines")
finally:
    with psycopg.connect(dbname="recovery_tmp") as admin:
        admin.execute("DROP POLICY synthetic_former_reader ON accounting.journal_lines")
assert verify_runtime_portfolio(restored_api, portfolio, updated) == coverage
print("All Accounting readers reconciled and revoked-only row exposure rejected", len(active))
assert verify_grant_inventory(restored_owner, updated) == {"active": len(remaining)}
assert verify_grants(restored_api, updated) == {"active": len(remaining), "revoked": 1}
print("Accounting inventory rejected an unlisted grant and reconciled revocation")
assert read("recovery_tmp") == expected == read("books_tmp", clerk)
print("Clerk statements, role and company isolation and both revocation boundaries passed")
PY

# Separate restored books: every former test and the original restore remain
# untouched. Uses the same freshly-created disposable cluster and roles only.
(cd ../../.. && python -m scripts.independence.accounting_mixed_restore)
