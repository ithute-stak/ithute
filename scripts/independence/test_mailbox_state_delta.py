import copy
import json
import unittest
from scripts.independence.mailbox_state_delta import MAILBOXES, PENDING, AUDIT, reconcile


def row(**values):
    return json.dumps(values, sort_keys=True)


class MailboxStateDeltaTest(unittest.TestCase):
    def setUp(self):
        self.before = {
            MAILBOXES: [row(id="box", tenant_id="one", status="suspended", display_name="Old", quota_bytes=100, updated_at="2026-01-01T00:00:00+00:00", password_hash="synthetic-hash"),
                        row(id="other", tenant_id="two", status="active", updated_at="2026-01-01T00:00:00+00:00")],
            PENDING: [row(mailbox_id="box", revision=2, status="suspended"),
                      row(mailbox_id="other", revision=1, status="active")],
            AUDIT: [row(id="old", tenant_id="one", actor="operator", action="mailbox.suspend", resource="box", created_at="old")],
            ("mail_operations", "mail_nodes"): [row(id="node")],
            ("mail_operations", "queue_reviews"): [row(id="review")],
        }
        self.after = copy.deepcopy(self.before)
        updated = json.loads(self.after[MAILBOXES][0])
        self.after[MAILBOXES][0] = row(**dict(updated, status="active", updated_at="2026-01-01T00:00:01+00:00"))
        self.after[PENDING][0] = row(mailbox_id="box", revision=3, status="active")
        self.after[AUDIT].append(row(id="new", tenant_id="one", actor="operator", action="mailbox.restore", resource="box", created_at="new"))

    def check(self):
        return reconcile(self.before, self.after, mailbox_id="box", tenant_id="one", actor_id="operator", action="mailbox.restore", changes={"status": "active"})

    def test_exact(self):
        self.assertEqual(self.check(), 3)

    def test_bad_changes(self):
        for change in (lambda v: v[PENDING].append(v[PENDING][0]),
                       lambda v: v[PENDING].__setitem__(0, row(mailbox_id="box", revision=4, status="active")),
                       lambda v: v[AUDIT].append(v[AUDIT][-1]),
                       lambda v: v[AUDIT].pop(0),
                       lambda v: v[MAILBOXES].pop(1),
                       lambda v: v["mail_operations", "queue_reviews"].clear()):
            with self.subTest(change=change):
                saved = copy.deepcopy(self.after)
                change(self.after)
                with self.assertRaises(ValueError):
                    self.check()
                self.after = saved

    def test_no_credential_or_foreign_change(self):
        for key, value in (("password_hash", "different"), ("tenant_id", "two"), ("updated_at", "2025-01-01T00:00:00+00:00")):
            saved = self.after[MAILBOXES][0]
            self.after[MAILBOXES][0] = row(**dict(json.loads(saved), **{key: value}))
            with self.assertRaises(ValueError):
                self.check()
            self.after[MAILBOXES][0] = saved
