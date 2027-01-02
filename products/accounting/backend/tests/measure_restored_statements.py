"""Bounded restricted-runtime statement workload on the existing disposable restore.

This is a test module, not a migration or a production workload driver.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from math import ceil
from pathlib import Path
from statistics import median
from threading import Barrier
from time import perf_counter
import json
import os
import resource

from ithute_accounting.access.membership import Scope
from ithute_accounting.persistence.database import connect
from ithute_accounting.persistence.models import Dates
from ithute_accounting.persistence.repository import transaction


LANES = 6
MIN_BATCHES = 120
MAX_BATCHES = 512
P95_MS = 2_000
MAX_MS = 5_000
DENIED = ("denied",)


@dataclass(frozen=True)
class Case:
    scope: Scope
    dates: Dates
    denied: bool = False


def workload_order(count, *, reverse):
    if not 1 <= count <= MAX_BATCHES // 2:
        raise ValueError("Statement fixture exceeds bounded workload size")
    order = tuple(range(count))
    if reverse:
        order = order[::-1]
    # Every case occurs at least twice in each direction. Each lane
    # receives a portion of the same predetermined total work.
    return order * max(2, ceil(MIN_BATCHES / count))


def latency(samples):
    if not samples or any(ms < 0 for ms in samples):
        raise ValueError("Missing or invalid latency samples")
    values = sorted(samples)
    return {
        "batches": len(values),
        "median_ms": round(median(values), 2),
        "p95_ms": round(values[ceil(0.95 * len(values)) - 1], 2),
        "max_ms": round(values[-1], 2),
        "above_2s": sum(ms > P95_MS for ms in values),
        "within_budget": (values[ceil(0.95 * len(values)) - 1] <= P95_MS
                          and values[-1] <= MAX_MS),
    }


def compare_under_load(read, expected, *, reverse):
    order = workload_order(len(expected), reverse=reverse)
    gate = Barrier(LANES)

    def lane(number):
        outcomes = []
        gate.wait(timeout=15)
        for index in order[number::LANES]:
            started = perf_counter()
            result = read(index)
            elapsed = (perf_counter() - started) * 1_000
            if result != expected[index]:
                # Do not log the statements, scopes or financial data.
                raise AssertionError(f"Statement comparison failed for fixture case {index}")
            outcomes.append((index, elapsed))
        return outcomes

    with ThreadPoolExecutor(max_workers=LANES) as pool:
        completed = [pair for batch in pool.map(lane, range(LANES)) for pair in batch]
    assert sorted(i for i, _ in completed) == sorted(order)
    return latency([elapsed for _, elapsed in completed])


def _assert_disposable(source_url, restored_url, owner_url):
    work = Path(os.environ["ACCOUNTING_TEST_CLUSTER"])
    port = os.environ["PGPORT"]
    if (not __debug__ or os.environ.get("PGHOST") != "127.0.0.1"
            or os.environ.get("PGUSER") != "regression" or port != "55457"
            or not (work / "db/postmaster.pid").is_file()):
        raise RuntimeError("Disposable Accounting cluster required")
    for url, user, db in (
        (source_url, "books_api", "books_tmp"),
        (restored_url, "books_api", "recovery_tmp"),
        (owner_url, "books_owner", "books_tmp"),
    ):
        if url.get_secret_value() != f"postgresql://{user}@127.0.0.1:{port}/{db}":
            raise RuntimeError("Unexpected Accounting fixture coordinates")


def read_case(url, case):
    """Use the actual runtime transaction, including current grant verification."""
    try:
        with transaction(url, case.scope) as books:
            if case.denied:
                raise AssertionError("Revoked or mismatched grant was accepted")
            reports = books.ledger.reports
            compiled = reports.statements(case.dates, case.scope.company.currency)
            # Independent existing queries must agree with the consolidated
            # statement; trial balances reconcile cumulative posted debits/credits.
            separate = {**reports.income_statement(case.dates),
                        **reports.balance_sheet(case.dates.ends)}
            assert all(compiled[k] == str(v) for k, v in separate.items())
            trial = reports.trial_balance(case.dates.ends)
            assert trial and sum(row["debit_minor"] for row in trial) == sum(
                row["credit_minor"] for row in trial
            )
            if case.scope.grant.role in ("viewer", "clerk"):
                assert books.audit() == []
            return compiled, trial
    except PermissionError as error:
        if not case.denied or str(error) != "Company unavailable":
            raise
        return DENIED


def measure(source_url, restored_url, owner_url, active, negative):
    _assert_disposable(source_url, restored_url, owner_url)
    # Inventory the entire disposable source before timing. Maintenance
    # is used only here, never for any of the timed runtime reads.
    with connect(owner_url, maintenance=True, read_snapshot=True) as owner:
        inventory = {
            row["company_id"]: row
            for row in owner.execute("""
                SELECT j.company_id, min(j.posted_on) AS starts,
                    max(j.posted_on) AS ends, count(DISTINCT j.id) AS journals,
                    count(*) AS lines
                FROM accounting.journals j JOIN accounting.journal_lines l
                  ON l.company_id=j.company_id AND l.journal_id=j.id
                WHERE j.status='posted'
                GROUP BY j.company_id
            """)
        }
    expected_keys = {
        (s.company.id, s.subject, s.grant.role) for s in active
        if s.company.id in inventory
    }
    ordered = sorted(
        (s for s in active if s.company.id in inventory),
        key=lambda s: (s.company.id, s.subject, s.grant.role),
    )
    assert len(ordered) == len(expected_keys)
    covered = {scope.company.id for scope in ordered}
    assert len(covered) >= 2
    cases = [
        Case(scope, Dates(starts=inventory[scope.company.id]["starts"],
                          ends=inventory[scope.company.id]["ends"]))
        for scope in ordered
    ]
    assert all(case.denied for case in negative) and len(negative) >= 3
    cases.extend(negative)
    # Validate bounded size before touching timed reads, and retain the
    # exact source result for every approved case and explicit denial.
    workload_order(len(cases), reverse=False)
    expected = tuple(read_case(source_url, case) for case in cases)
    assert all(result == DENIED for result in expected[len(ordered):])
    for case, result in zip(cases, expected):
        assert read_case(restored_url, case) == result

    results = []
    # Alternate source/restore ordering to expose warm-cache bias. Every
    # case is checked in both databases in forward and reverse sequences.
    for reverse in (False, True):
        configs = (("source", source_url), ("restore", restored_url))
        if reverse:
            configs = configs[::-1]
        for label, url in configs:
            report = compare_under_load(lambda i: read_case(url, cases[i]),
                                        expected, reverse=reverse)
            row = {"database": label, "order": "reverse" if reverse else "forward",
                   **report}
            print("Accounting restricted statement timing", json.dumps(row), flush=True)
            results.append(row)
    # Report exact fixture scope; companies with no active reader are
    # intentionally excluded, not given an artificial runtime grant.
    print("Accounting restricted statement workload", json.dumps({
        "lanes": LANES, "approved_grants": len(ordered),
        "companies": len(covered), "posted_journals": sum(
            inventory[c]["journals"] for c in covered),
        "posted_lines": sum(inventory[c]["lines"] for c in covered),
        "posted_companies_without_reader": len(set(inventory) - covered),
        "negative_cases": len(negative), "peak_process_rss_kib": resource.getrusage(
            resource.RUSAGE_SELF).ru_maxrss,
    }), flush=True)
    # These are the existing two-second fixture latency objective and a
    # separate hard five-second per-batch cap. They are not a live SLA.
    assert all(row["within_budget"] for row in results), (
        "Restricted statement workload exceeded fixture budget"
    )
    return results
