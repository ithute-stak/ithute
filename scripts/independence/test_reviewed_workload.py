"""Unit tests of acceptance accounting only; not real product performance proof."""

import threading
from unittest import TestCase, main, mock

from scripts.independence.reviewed_workload import (
    READS_PER_BATCH, ROUNDS, additions, evidence, measure_batches, metrics, reader_indices, rounds, unchanged_except,
)


class ReviewedWorkloadTests(TestCase):
    def test_parallel_rounds_collect_every_lane_and_reverse_order(self):
        seen = {}
        lock = threading.Lock()

        def record(kind, lane, index):
            with lock:
                seen.setdefault((kind, lane), []).append(index)
            return index

        writes, reads = measure_batches(
            lambda lane, n: record("write", lane, n),
            lambda lane, n: [record("read", lane, n)] * READS_PER_BATCH,
            reverse=True,
        )
        self.assertEqual(len(writes), 48)
        self.assertEqual(len(reads), 384)
        self.assertEqual(set(seen), {("write", 0), ("write", 1), ("read", 0), ("read", 1)})
        for order in seen.values():
            self.assertEqual(order, list(rounds(True)))

    def test_propagates_product_failure_and_partial_batches(self):
        def fail(lane, n):
            if lane == 1 and n == 2:
                raise ValueError("real assertion")
            return 1

        with self.assertRaisesRegex(ValueError, "real assertion"):
            measure_batches(fail, lambda *_: [2] * READS_PER_BATCH)
        with self.assertRaisesRegex(AssertionError, "Incomplete read batch"):
            measure_batches(lambda *_: 1, lambda *_: [2])

    def test_reader_indices_never_mutate_and_are_bounded(self):
        for size in (128, 256):
            indices = [i for lane in (0, 1) for n in range(ROUNDS) for i in reader_indices(n, lane, size)]
            self.assertTrue(all(ROUNDS <= i < size for i in indices))
            self.assertGreater(len(set(indices)), (size - ROUNDS) // 2)
        with self.assertRaises(ValueError):
            reader_indices(0, 2, 128)

    def test_complete_metrics_preserve_slow_tail_and_bad_samples(self):
        self.assertEqual(metrics([1, 2, 3, 2001], 4), dict(
            count=4, median_ms=2.5, p95_ms=2001, max_ms=2001, over_two_seconds=1))
        for values, count in (([1], 2), ([], 0), ([float("nan")], 1), ([-1], 1), ([True], 1)):
            with self.assertRaises(ValueError):
                metrics(values, count)

    @mock.patch("scripts.independence.reviewed_workload.process_peak_rss_mib")
    def test_latency_and_memory_bounds_are_separate(self, memory):
        writes, reads = [42] * 48, [1] * 384
        memory.return_value = 100
        self.assertTrue(evidence(writes, reads, reverse=False, secured=True)["within_bounds"])
        writes[-1] = 2001
        result = evidence(writes, reads, reverse=True, secured=True)
        self.assertEqual(result["reviewed_workflow"]["over_two_seconds"], 1)
        self.assertFalse(result["within_bounds"])
        writes[-1] = 42
        memory.return_value = 513
        self.assertFalse(evidence(writes, reads, reverse=True, secured=True)["within_bounds"])

    def test_exact_snapshot_reconciliation_rejects_loss_duplication_and_side_effects(self):
        archive, unrelated = ("fixture", "archive"), ("fixture", "unrelated")
        a, b, c = '{"id": 1}', '{"id": 2}', '{"id": 3}'
        before = {archive: [a, b], unrelated: [a]}
        after = {archive: [a, b, c], unrelated: [a]}
        self.assertEqual(additions(before, after, archive, 1), [{"id": 3}])
        unchanged_except(before, after, {archive})
        for bad in ([a, c], [a, b, c, c], [a, b]):
            with self.assertRaises(ValueError):
                additions(before, after | {archive: bad}, archive, 1)
        for bad in ({archive: [a, b, c]}, after | {unrelated: [b]}):
            with self.assertRaises(ValueError):
                unchanged_except(before, bad, {archive})


if __name__ == "__main__":
    main()
