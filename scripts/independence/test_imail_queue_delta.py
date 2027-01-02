"""Pure reconciliation negatives; not PostgreSQL or transport evidence."""
from datetime import UTC, datetime
import json
from unittest import TestCase, main

from scripts.independence.imail_queue_delta import exact_queue_delta


class QueueDeltaTests(TestCase):
    def setUp(self):
        self.when = datetime(2027, 1, 1, tzinfo=UTC)
        self.original = dict(id="a", status="queued", auth_secret_encrypted="fake",
                             sent_at=None, updated_at="previous", owner="owner",
                             body="private", attachments=["AAEC"])
        self.pending = self.original | dict(id="b", status="sending", owner="other")
        self.sent = self.original | dict(status="sent", auth_secret_encrypted=None,
                                         sent_at=self.when.isoformat(), updated_at="new")
        self.before = self.snapshot(self.original, self.pending)
        self.after = self.snapshot(self.sent, self.pending)
        self.approved = {"a": self.when}

    @staticmethod
    def snapshot(*rows):
        return {"scheduled_mail": tuple(map(json.dumps, rows)), "series": ("retained",)}

    def test_exact_receipt(self):
        self.assertEqual(exact_queue_delta(self.before, self.after, self.approved), 1)

    def test_content_and_owner_change(self):
        for key, value in (("attachments", ["AwQF"]), ("owner", "wrong"), ("body", "changed")):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "content"):
                exact_queue_delta(self.before, self.snapshot(self.sent | {key: value}, self.pending),
                                  self.approved)

    def test_wrong_receipt_or_remaining_authority(self):
        for changes in (dict(status="sending"), dict(sent_at=None),
                        dict(sent_at="2027-01-02T00:00:00+00:00"), dict(auth_secret_encrypted="fake")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                exact_queue_delta(self.before, self.snapshot(self.sent | changes, self.pending),
                                  self.approved)

    def test_unapproved_loss_and_duplicates(self):
        for candidate in (
            self.snapshot(self.sent), self.snapshot(self.sent, self.pending, self.sent),
            self.snapshot(self.sent, self.pending | dict(status="sent")),
            self.snapshot(self.sent, self.pending) | {"series": ("changed",)},
        ):
            with self.subTest(candidate=candidate), self.assertRaises(ValueError):
                exact_queue_delta(self.before, candidate, self.approved)

    def test_missing_scope(self):
        for accepted in ({}, {"missing": self.when}):
            with self.assertRaises(ValueError):
                exact_queue_delta(self.before, self.after, accepted)


if __name__ == "__main__":
    main()
