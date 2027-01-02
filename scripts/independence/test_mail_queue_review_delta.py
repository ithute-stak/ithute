import unittest

from scripts.independence.mail_queue_review_delta import AUDIT, REVIEW, review_delta


class ReviewDelta(unittest.TestCase):
    def setUp(self):
        self.old = {REVIEW: ["original"], AUDIT: ["prior-request", "prior-decision"],
                    ("mail_operations", "mail_nodes"): ["retained"], ("public", "other"): []}
        self.new = {**self.old, REVIEW: ["original", "new"],
                    AUDIT: ["prior-request", "prior-decision", "new-request", "new-decision"]}

    def test_complete_review_and_decision(self):
        self.assertEqual(review_delta(self.old, self.new, requests=1, decisions=1), 2)

    def test_request_only_and_decision_only(self):
        pending = {**self.new, AUDIT: self.new[AUDIT][:-1]}
        self.assertEqual(review_delta(self.old, pending, requests=1, decisions=0), 1)
        self.assertEqual(review_delta(pending, self.new, requests=0, decisions=1), 1)

    def test_missing_changed_or_duplicate_history(self):
        for rows in (["new"], ["changed", "new"], ["original", "new", "new"]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                review_delta(self.old, {**self.new, REVIEW: rows}, requests=1, decisions=1)
        for event in ("prior-request", "prior-decision", "new-decision"):
            with self.subTest(event=event), self.assertRaises(ValueError):
                review_delta(self.old, {**self.new, AUDIT: [x for x in self.new[AUDIT] if x != event]},
                             requests=1, decisions=1)

    def test_unrelated_change_or_missing_table(self):
        with self.assertRaises(ValueError):
            review_delta(self.old, {**self.new, ("public", "other"): ["unexpected"]}, requests=1, decisions=1)
        with self.assertRaises(ValueError):
            review_delta(self.old, {k: v for k, v in self.new.items() if k != AUDIT}, requests=1, decisions=1)

    def test_bad_counts(self):
        for requests, decisions in ((True, 1), (1, -1), (0, 0), (1, 2)):
            with self.subTest(requests=requests, decisions=decisions), self.assertRaises(ValueError):
                review_delta(self.old, self.new, requests=requests, decisions=decisions)
