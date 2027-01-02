import unittest
from scripts.independence.workload_archive import validate_partial_snapshot

AUDIT = ("fixture", "audit")
DATA = ("fixture", "records")


class WorkloadArchiveTests(unittest.TestCase):
    def test_only_intentional_audit_omission(self):
        source = {AUDIT: ["a", "b"], DATA: ["x", "x", "y"]}
        partial = {AUDIT: [], DATA: ["y", "x", "x"]}
        validate_partial_snapshot(source, partial, AUDIT)
        self.assertEqual(source, {AUDIT: ["a", "b"], DATA: ["x", "x", "y"]})

    def test_reject_unrelated_loss_or_extra_or_duplicate(self):
        source = {AUDIT: ["a"], DATA: ["x", "x", "y"]}
        for data in (["x", "y"], ["x", "x", "x", "y"], ["z", "x", "y"]):
            with self.subTest(data=data), self.assertRaises(AssertionError):
                validate_partial_snapshot(source, {AUDIT: [], DATA: data}, AUDIT)

    def test_missing_table_empty_source_or_unchanged_snapshot_fails(self):
        for source, partial in (
            ({AUDIT: ["a"], DATA: ["x"]}, {DATA: ["x"]}),
            ({AUDIT: [], DATA: ["x"]}, {AUDIT: [], DATA: ["x"]}),
            ({AUDIT: ["a"], DATA: ["x"]}, {AUDIT: ["a"], DATA: ["x"]}),
        ):
            with self.subTest(source=source, partial=partial), self.assertRaises(AssertionError):
                validate_partial_snapshot(source, partial, AUDIT)
