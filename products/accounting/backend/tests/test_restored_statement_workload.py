"""Exercise the workload's scheduling and fail-closed comparison locally."""
from collections import Counter
from threading import Lock
import unittest

from measure_restored_statements import (
    LANES, MAX_BATCHES, MIN_BATCHES, compare_under_load, latency, workload_order,
)


class RestoredStatementWorkloadTest(unittest.TestCase):
    def test_every_case_repeated_in_both_orders(self):
        for count in (3, 7, 31, 64, MAX_BATCHES // 2):
            a = workload_order(count, reverse=False)
            b = workload_order(count, reverse=True)
            self.assertGreaterEqual(len(a), MIN_BATCHES)
            self.assertLessEqual(len(a), MAX_BATCHES)
            self.assertEqual(Counter(a), Counter(b))
            self.assertGreaterEqual(min(Counter(a).values()), 2)
            self.assertEqual(a[:count], tuple(range(count)))
            self.assertEqual(b[:count], tuple(range(count - 1, -1, -1)))
        for invalid in (0, MAX_BATCHES // 2 + 1):
            with self.assertRaises(ValueError):
                workload_order(invalid, reverse=False)

    def test_all_scheduled_reads_compared_by_concurrent_lanes(self):
        counts = Counter()
        guard = Lock()
        expected = ("fixture-a", "fixture-b", "denied", "fixture-c")
        def read(index):
            with guard:
                counts[index] += 1
            return expected[index]

        report = compare_under_load(read, expected, reverse=True)
        self.assertEqual(counts, Counter(workload_order(len(expected), reverse=True)))
        self.assertEqual(report["batches"], sum(counts.values()))
        self.assertGreaterEqual(report["max_ms"], report["p95_ms"])
        self.assertGreater(LANES, 1)

    def test_mismatched_statement_fails(self):
        with self.assertRaisesRegex(AssertionError, "fixture case 1"):
            compare_under_load(
                lambda i: ("changed" if i == 1 else "exact"),
                ("exact", "expected", "exact"), reverse=False,
            )

    def test_nearest_rank_and_slow_count(self):
        self.assertEqual(latency([1] * 18 + [2_001, 5_100]), {
            "batches": 20, "median_ms": 1, "p95_ms": 2_001,
            "max_ms": 5_100, "above_2s": 2, "within_budget": False,
        })
        self.assertFalse(latency([2_000.001] * 20)["within_budget"])
        self.assertTrue(latency([2_000] * 20)["within_budget"])
        with self.assertRaises(ValueError):
            latency([])
        with self.assertRaises(ValueError):
            latency([-1])
