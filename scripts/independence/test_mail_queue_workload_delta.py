import copy
import json
import unittest
from uuid import uuid4

from scripts.independence.mail_queue_review_delta import AUDIT, REVIEW
from scripts.independence.mail_queue_workload_delta import compare


class MailQueueWorkloadDeltaTest(unittest.TestCase):
    def setUp(self):
        self.tenant, self.snap, self.requester, self.reviewer = [str(uuid4()) for _ in range(4)]
        self.other = str(uuid4())
        self.key = (self.tenant, self.snap, "001AB")
        self.row = dict(tenant_id=self.tenant, snapshot_id=self.snap, queue_id="001AB",
                        actor=self.requester, action="retry", created_at="2026-01-01T00:00:00+00:00")
        self.request = dict(id=str(uuid4()), tenant_id=self.tenant, actor=self.requester,
                            resource="001AB", action="queue.review.retry",
                            created_at=self.row["created_at"])
        self.event = dict(id=str(uuid4()), tenant_id=self.tenant, actor=self.reviewer,
                          resource=f"{self.snap}/001AB/retry", action="queue.approved",
                          created_at="2026-01-01T00:00:01+00:00")
        self.before = {REVIEW: [json.dumps(self.row)], AUDIT: [json.dumps(self.request)],
                       ("mail_operations", "accounts"): [self.tenant, self.other]}
        self.expected = {self.key: (self.reviewer, "approved")}

    def after(self, event=None):
        result = copy.deepcopy(self.before)
        result[AUDIT].append(json.dumps(event or self.event))
        return result

    def test_exact_append_only(self):
        self.assertEqual(compare(self.before, self.after(), self.expected),
                         {self.key: self.event["id"]})

    def test_wrong_actor_tenant_action_time_or_identity_rejected(self):
        for change in (dict(actor=self.requester), dict(tenant_id=self.other),
                       dict(action="queue.rejected"),
                       dict(resource=f"{self.snap}/001AB/delete"),
                       dict(created_at="2025-12-31T23:59:59+00:00"),
                       dict(id=self.request["id"])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                compare(self.before, self.after(self.event | change), self.expected)

    def test_unchanged_request_and_foreign_rows_required(self):
        for key, replacement in ((REVIEW, [json.dumps(self.row | {"actor": self.reviewer})]),
                                 (("mail_operations", "accounts"), [self.tenant]),
                                 (AUDIT, [json.dumps(self.event)])):
            after = self.after()
            after[key] = replacement
            with self.subTest(key=key), self.assertRaises(ValueError):
                compare(self.before, after, self.expected)

    def test_no_duplicate_or_extra_decision(self):
        after = self.after()
        after[AUDIT].append(json.dumps(self.event | {"id": str(uuid4())}))
        with self.assertRaises(ValueError):
            compare(self.before, after, self.expected)


if __name__ == "__main__":
    unittest.main()
