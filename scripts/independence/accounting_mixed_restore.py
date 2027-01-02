"""Post-restore maker/checker and stable-period reads on one disposable cluster.

Invoked only by Accounting's PostgreSQL test script, after its existing tests.
No external providers, inherited application URLs or production-data inputs.
"""
from contextlib import closing
from datetime import date
from pathlib import Path
from secrets import token_hex
from time import perf_counter
from uuid import uuid4
import json
import os
import subprocess

import psycopg
from psycopg import sql
from psycopg.errors import CheckViolation, InsufficientPrivilege, UniqueViolation

from ithute_accounting.access.membership import Grant, Scope
from ithute_accounting.companies.model import Company
from ithute_accounting.configuration.settings import Access, Catalog, Settings, database
from ithute_accounting.ledger.models import Journal, Line
from ithute_accounting.persistence.database import connect
from ithute_accounting.persistence.migrate import bootstrap, migrate, provision
from ithute_accounting.persistence.models import Account, Dates
from ithute_accounting.persistence.repository import transaction

from .accounting_journal_delta import verify_journal_delta
from .reviewed_workload import ROUNDS, READS_PER_BATCH, additions, evidence, measure_batches, unchanged_except

SOURCE = "mixed_books_tmp"
RESTORES = ("mixed_forward_tmp", "mixed_reverse_tmp")
FIRST = Dates(starts=date(2027, 1, 1), ends=date(2027, 1, 31))
SECOND = Dates(starts=date(2027, 2, 1), ends=date(2027, 2, 28))
YEAR = Dates(starts=FIRST.starts, ends=SECOND.ends)
HISTORY = 128


def fixture_cluster():
    work = Path(os.environ["ACCOUNTING_TEST_CLUSTER"]).resolve(strict=True)
    data = work / "db"
    if (not __debug__ or not (data / "postmaster.pid").is_file()
            or os.environ.get("PGHOST") != "127.0.0.1"
            or os.environ.get("PGPORT") != "55457"
            or os.environ.get("PGUSER") != "regression"
            or not os.environ.get("PGPASSWORD")):
        raise RuntimeError("Accounting disposable test cluster required")
    # Verify the actual cluster identity before creating any database. The
    # caller already created this unique disposable directory and password.
    with closing(psycopg.connect(
            host="127.0.0.1", port=55457, user="regression", dbname="postgres",
            password=os.environ["PGPASSWORD"], connect_timeout=5)) as conn:
        if Path(conn.execute("SHOW data_directory").fetchone()[0]).resolve() != data:
            raise RuntimeError("Unexpected Accounting test data directory")
        names = {r[0] for r in conn.execute("SELECT datname FROM pg_database")}
        if names & {SOURCE, *RESTORES}:
            raise RuntimeError("Mixed workload requires fresh disposable databases")
    env = {k: os.environ[k] for k in ("PATH", "PGHOST", "PGPORT", "PGUSER", "PGPASSWORD")}
    env.update(HOME=str(work), LC_ALL="C")

    def pg(*args):
        subprocess.run(args, cwd=work, env=env, check=True, timeout=90,
                       stdout=subprocess.DEVNULL)
    return work, pg


def url(role, name):
    if role not in ("books_api", "books_owner") or name not in (SOURCE, *RESTORES):
        raise ValueError("Unexpected fixture URL")
    return database({"ACCOUNTING_DATABASE_URL": f"postgresql://{role}@127.0.0.1:55457/{name}"})


def snapshot(name):
    # Exact stored rows of every Accounting table, outside timed operations,
    # without dumping fixture contents into logs or manipulating old tables.
    with connect(url("books_owner", name), maintenance=True, read_snapshot=True) as conn:
        tables = conn.execute("""
            SELECT tablename FROM pg_tables WHERE schemaname='accounting' ORDER BY tablename
        """).fetchall()
        return {r["tablename"]: tuple(row["value"] for row in conn.execute(
            sql.SQL("SELECT to_jsonb(r)::text AS value FROM {} r ORDER BY value")
            .format(sql.Identifier("accounting", r["tablename"]))))
            for r in tables}


def failure(expected, operation):
    try:
        operation()
    except expected:
        return
    raise AssertionError("Expected restricted operation to fail")


def submit(api, scope, entry):
    with transaction(api, scope) as books:
        return books.ledger.submit(entry)


def approve(api, scope, journal):
    with transaction(api, scope) as books:
        books.ledger.approve(journal)


def lookup(api, scope, journal):
    with transaction(api, scope) as books:
        return books.ledger.journal(journal)


def statement(api, scope, dates):
    with transaction(api, scope) as books:
        reports = books.ledger.reports
        result = reports.statements(dates, scope.company.currency)
        trial = reports.trial_balance(dates.ends)
        assert trial and sum(r["debit_minor"] for r in trial) == sum(r["credit_minor"] for r in trial)
        independent = {**reports.income_statement(dates), **reports.balance_sheet(dates.ends)}
        assert all(result[k] == str(v) for k, v in independent.items())
        assert books.audit() == []  # Viewer never obtains privileged audit data
        return result, trial


def source_fixture(pg):
    pg("createdb", "-O", "books_owner", SOURCE)
    owner = url("books_owner", SOURCE)
    api = url("books_api", SOURCE)
    companies = [Company(id=uuid4(), slug=f"fixture-{lane}", name=f"Fixture {lane}",
                         currency="LSL", timezone="Africa/Maseru") for lane in (0, 1)]
    roles = ("owner", "clerk", "approver", "viewer")
    access = Access(members=[
        dict(subject=f"fixture-{lane}-{role}", token_sha256=token_hex(32),
             grants=[dict(company_id=company.id, role=role)])
        for lane, company in enumerate(companies) for role in roles])
    settings = Settings(catalog=Catalog(companies=companies), access=access, database_url=owner)
    migrate(settings, "books_api")
    bootstrap(settings)
    provision(settings)
    scopes = [{role: Scope(subject=f"fixture-{lane}-{role}", company=company,
                           grant=Grant(company_id=company.id, role=role)) for role in roles}
              for lane, company in enumerate(companies)]
    accounts = []
    for lane, grants in enumerate(scopes):
        with transaction(api, grants["owner"]) as books:
            year = books.add_year(YEAR)
            prior_period = books.add_period(year.id, FIRST)
            books.add_period(year.id, SECOND)
            asset = books.add_account(Account(code="100", name="Cash", kind="asset")).id
            income = books.add_account(Account(code="400", name="Income", kind="income")).id
            accounts.append((asset, income))
        for index in range(HISTORY):
            record = entry(accounts, lane, index, previous=True)
            jid = submit(api, grants["clerk"], record)
            approve(api, grants["approver"], jid)
        with transaction(api, grants["owner"]) as books:
            assert books.close_period(prior_period.id).closed
    return scopes, accounts


def entry(accounts, lane, index, *, previous=False):
    # Identical references per company, deliberately distinct exact amounts.
    amount = (lane + 1) * 1000 + index + 1
    asset, income = accounts[lane]
    return Journal(reference=f"{'prior' if previous else 'mixed'}-{index}",
                   description="Synthetic reviewed journal",
                   posted_on=date(2027, 1, 1 + index % 31) if previous else SECOND.ends,
                   currency="LSL",
                   lines=(Line(account_id=asset, debit_minor=amount),
                          Line(account_id=income, credit_minor=amount)))


def run_restore(name, scopes, accounts, before, *, reverse):
    api, source = url("books_api", name), url("books_api", SOURCE)
    assert snapshot(name) == before
    old = [statement(source, grants["viewer"], FIRST) for grants in scopes]
    windows = [Dates(starts=date(2027, 1, 1 + i % 4), ends=date(2027, 1, 8 + i))
               for i in range(16)]
    expected_windows = [[statement(source, grants["viewer"], dates) for dates in windows]
                        for grants in scopes]
    assert [statement(api, grants["viewer"], FIRST) for grants in scopes] == old
    assert [[statement(api, grants["viewer"], dates) for dates in windows]
            for grants in scopes] == expected_windows
    for lane, grants in enumerate(scopes):
        denied = Scope(subject=grants["viewer"].subject, company=scopes[1-lane]["viewer"].company,
                       grant=scopes[1-lane]["viewer"].grant)
        failure(PermissionError, lambda: statement(api, denied, FIRST))
        failure(InsufficientPrivilege, lambda: submit(api, grants["viewer"], entry(accounts, lane, 0)))
        closed_entry = entry(accounts, lane, 0).model_copy(update={"posted_on": FIRST.ends})
        failure(CheckViolation, lambda: submit(api, grants["clerk"], closed_entry))
    assert snapshot(name) == before

    completed = [{}, {}]

    def write(lane, index):
        grants = scopes[lane]
        proposed = entry(accounts, lane, index)
        started = perf_counter()
        jid = submit(api, grants["clerk"], proposed)
        pending = lookup(api, grants["viewer"], jid)
        assert pending["status"] == "pending" and pending["submitted_by"] == grants["clerk"].subject
        failure(InsufficientPrivilege, lambda: approve(api, grants["clerk"], jid))
        approve(api, grants["approver"], jid)
        # Separate read-only receipt after the approved transaction commits.
        receipt = lookup(api, grants["viewer"], jid)
        assert receipt["status"] == "posted" and receipt["decided_by"] == grants["approver"].subject
        assert receipt["reference"] == proposed.reference and receipt["posted_on"] == SECOND.ends
        assert receipt["lines"] == [line.model_dump() for line in proposed.lines]
        duration = (perf_counter() - started) * 1000
        # Manual journal references cannot be re-inserted; a conflicting reply
        # must resolve by readback, never by another committed journal.
        failure(UniqueViolation, lambda: submit(api, grants["clerk"], proposed))
        failure(CheckViolation, lambda: approve(api, grants["approver"], jid))
        failure(LookupError, lambda: lookup(api, scopes[1-lane]["viewer"], jid))
        assert lookup(api, grants["viewer"], jid) == receipt
        completed[lane][index] = jid
        return duration

    def read(lane, index):
        # Stable historical date window excludes the new posted period.
        # Every read also queries all posted trial-balance history to that date.
        values = []
        for offset in range(READS_PER_BATCH):
            case = (index * 5 + offset * 3 + lane) % len(windows)
            started = perf_counter()
            assert statement(api, scopes[lane]["viewer"], windows[case]) == expected_windows[lane][case]
            values.append((perf_counter() - started) * 1000)
        return values

    writes, reads = measure_batches(write, read, reverse=reverse)
    after = snapshot(name)
    new_journals = additions(before, after, "journals", 2 * ROUNDS)
    new_lines = additions(before, after, "journal_lines", 4 * ROUNDS)
    new_audit = additions(before, after, "audit", 8 * ROUNDS)
    unchanged_except(before, after, {"journals", "journal_lines", "audit"})
    expected_ids = {}
    for lane, grants in enumerate(scopes):
        assert set(completed[lane]) == set(range(ROUNDS))
        company = str(grants["viewer"].company.id)
        expected_ids.update({(company, str(jid)): (lane, index)
                             for index, jid in completed[lane].items()})
        assert statement(api, grants["viewer"], FIRST) == old[lane]
        assert [statement(api, grants["viewer"], dates) for dates in windows] == expected_windows[lane]
        report, trial = statement(api, grants["viewer"], YEAR)
        total = sum((lane + 1) * 1000 + index + 1 for index in range(HISTORY))
        total += sum((lane + 1) * 1000 + index + 1 for index in range(ROUNDS))
        assert report["profit_minor"] == report["assets_minor"] == str(total)
        assert sum(r["debit_minor"] for r in trial) == sum(r["credit_minor"] for r in trial) == total
    expected = {}
    for (company, jid), (lane, index) in expected_ids.items():
        record = entry(accounts, lane, index)
        grants = scopes[lane]
        expected[company, jid] = dict(
            header=dict(reference=record.reference, description=record.description,
                        currency=record.currency, kind=record.kind, posted_on=record.posted_on.isoformat(),
                        status="posted", submitted_by=grants["clerk"].subject,
                        decided_by=grants["approver"].subject, rejection=None,
                        reversal_of=None, event=None, rule_version=None),
            lines=[line.model_dump(mode="json") for line in record.lines],
        )
    assert verify_journal_delta(new_journals, new_lines, new_audit, expected) == 2 * ROUNDS
    assert snapshot(SOURCE) == before
    report = evidence(writes, reads, reverse=reverse, secured=None)
    report.update(product="accounting", runtime_db_role="books_api",
                  optional_product_security="not exercised by database transaction fixture",
                  companies=2, prior_journals=2*HISTORY, stable_read_windows=len(windows),
                  new_posted_journals=len(new_journals), new_lines=len(new_lines),
                  new_audit_entries=len(new_audit), exact_duplicate_conflicts=2*ROUNDS)
    print(json.dumps(report), flush=True)
    assert report["within_bounds"], "Accounting mixed restore workload exceeded declared bounds"


def main():
    work, pg = fixture_cluster()
    scopes, accounts = source_fixture(pg)
    before = snapshot(SOURCE)
    assert len(before["journals"]) == 2 * HISTORY
    assert len(before["journal_lines"]) == 4 * HISTORY
    archive = work / "mixed-books.dump"
    pg("pg_dump", "-Fc", "-f", str(archive), SOURCE)
    for reverse, name in enumerate(RESTORES):
        pg("createdb", "-O", "books_owner", name)
        pg("pg_restore", "--exit-on-error", "--single-transaction", "-d", name, str(archive))
        pg("psql", "-X", "-v", "ON_ERROR_STOP=1", "-d", "postgres", "-c",
           f"REVOKE ALL ON DATABASE {name} FROM PUBLIC; GRANT CONNECT ON DATABASE {name} TO books_api")
        run_restore(name, scopes, accounts, before, reverse=bool(reverse))


if __name__ == "__main__":
    main()
