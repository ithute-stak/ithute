"""Bounded synthetic acceptance evidence, independent of product implementation.

Two writer lanes and two reader lanes start every batch together. Durations
are measured by the real loopback operations, not the scheduler. The memory
ceiling is for the Python client/API runner (Linux peak RSS), not PostgreSQL,
Redis, native clients or total deployment memory. No real-provider evidence
or automatic readiness award is implied by a successful result.
"""

from concurrent.futures import ThreadPoolExecutor
from math import ceil, isfinite
from statistics import median
from threading import Barrier
import resource

ROUNDS = 24
READS_PER_BATCH = 8
LATENCY_LIMIT_MS = 2000
PROCESS_RSS_LIMIT_MIB = 512


def rounds(reverse=False):
    return tuple(reversed(range(ROUNDS))) if reverse else tuple(range(ROUNDS))


def reader_indices(round_index, lane, size):
    # Keep reads off the rows that can mutate. Coverage is deterministic and
    # covers unchanged low/high values, independently of lane scheduling.
    if size <= ROUNDS or lane not in (0, 1) or round_index not in range(ROUNDS):
        raise ValueError("Invalid bounded workload coordinates")
    return tuple(
        ROUNDS + (round_index * 17 + lane * 43 + i * 53) % (size - ROUNDS)
        for i in range(READS_PER_BATCH)
    )


def measure_batches(write, read, *, reverse=False):
    """Run two genuine writer tasks alongside two reader tasks each round.

    Failure cancels the barrier and propagates instead of suppressing errors
    or reporting a partial batch. Product callbacks check real results.
    """
    gate = Barrier(4, timeout=15)
    order = rounds(reverse)

    def lane(slot):
        samples = []
        try:
            for index in order:
                gate.wait()
                if slot < 2:
                    samples.append(write(slot, index))
                else:
                    batch = list(read(slot - 2, index))
                    if len(batch) != READS_PER_BATCH:
                        raise AssertionError("Incomplete read batch")
                    samples.extend(batch)
                gate.wait()
        except BaseException:
            gate.abort()
            raise
        return samples

    with ThreadPoolExecutor(max_workers=4) as pool:
        # Collect every future, preserving underlying failures even if a
        # different lane first reports the barrier breaking.
        futures = [pool.submit(lane, slot) for slot in range(4)]
        values, errors = [], []
        for future in futures:
            try:
                values.append(future.result())
            except BaseException as exc:
                errors.append(exc)
        if errors:
            from threading import BrokenBarrierError

            raise next((exc for exc in errors if not isinstance(exc, BrokenBarrierError)), errors[0])
    writes = values[0] + values[1]
    reads = values[2] + values[3]
    if len(writes) != 2 * ROUNDS or len(reads) != 2 * ROUNDS * READS_PER_BATCH:
        raise AssertionError("Incomplete reviewed workload")
    return writes, reads


def metrics(values, count):
    if len(values) != count or count < 1:
        raise ValueError("Incomplete timing sample")
    if any(isinstance(v, bool) or not isinstance(v, (float, int)) or not isfinite(v) or v < 0 for v in values):
        raise ValueError("Invalid timing sample")
    ordered = sorted(values)
    return dict(
        count=count,
        median_ms=round(median(ordered), 2),
        p95_ms=ordered[ceil(0.95 * count) - 1],
        max_ms=ordered[-1],
        over_two_seconds=sum(v > LATENCY_LIMIT_MS for v in ordered),
    )


def process_peak_rss_mib():
    # CI uses Ubuntu; getrusage uses bytes on Darwin, KiB on Linux.
    import sys
    if sys.platform.startswith("linux"):
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    if sys.platform == "darwin":
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)
    raise RuntimeError("Peak RSS units not supported on this runner")


def evidence(writes, reads, *, reverse, secured):
    write_metrics = metrics(writes, 2 * ROUNDS)
    read_metrics = metrics(reads, 2 * ROUNDS * READS_PER_BATCH)
    memory = process_peak_rss_mib()
    return dict(
        order="reverse" if reverse else "forward",
        security=secured,
        writers=2,
        readers=2,
        rounds=ROUNDS,
        checked_writes=write_metrics["count"],
        checked_reads=read_metrics["count"],
        unexpected_errors=0,
        latency_limit_ms=LATENCY_LIMIT_MS,
        python_process_peak_rss_mib=round(memory, 2),
        python_process_rss_limit_mib=PROCESS_RSS_LIMIT_MIB,
        reviewed_workflow=write_metrics,
        concurrent_read=read_metrics,
        within_bounds=(
            write_metrics["over_two_seconds"] == read_metrics["over_two_seconds"] == 0
            and memory <= PROCESS_RSS_LIMIT_MIB
        ),
    )


def additions(before, after, table, expected):
    """Return only newly committed rows, proving all prior raw bytes survive."""
    import json
    if table not in before or table not in after:
        raise ValueError("Missing reconciled table")
    old_rows, new_rows = before[table], after[table]
    old, new = set(old_rows), set(new_rows)
    if len(old) != len(old_rows) or len(new) != len(new_rows):
        raise ValueError("Duplicate snapshot row")
    if not old <= new:
        raise ValueError("Existing stored row changed or was lost")
    added = new - old
    if len(added) != expected or len(new_rows) - len(old_rows) != expected:
        raise ValueError("Unexpected new row count")
    return [json.loads(text) for text in sorted(added)]


def unchanged_except(before, after, changed):
    """Prevent undeclared side effects, including dropped/added tables."""
    if before.keys() != after.keys() or not set(changed) <= before.keys():
        raise ValueError("Snapshot table set changed")
    if any(before[key] != after[key] for key in before if key not in changed):
        raise ValueError("Unrelated table changed")
