"""Pure versioned receipt contract, with no service or data dependencies."""
import unittest
from uuid import UUID, uuid4, uuid5

from ithute_mail_operations.desired_state import audit_action, audit_id, receipt, MAX_REVISION


class DesiredStateTest(unittest.TestCase):
    def test_exact_repeatable_identity(self):
        box, tenant, reference = uuid4(), uuid4(), uuid4()
        expected_id = uuid5(box, "mailbox-desired-state-v1:" + reference.hex)
        self.assertEqual(audit_id(box, reference), expected_id)
        self.assertEqual(audit_id(box, reference), expected_id)
        self.assertNotEqual(audit_id(uuid4(), reference), expected_id)
        self.assertNotEqual(audit_id(box, uuid4()), expected_id)
        for status, revision in (("active", 1), ("suspended", MAX_REVISION)):
            action = audit_action(status, revision)
            self.assertEqual(receipt(action, mailbox_id=box, tenant_id=tenant, request_id=reference),
                dict(mailbox_id=box, tenant_id=tenant, request_id=reference,
                     status=status, expected_revision=revision, revision=revision+1,
                     sync="pending", dispatched=False))

    def test_reject_invalid_versions_and_revisions(self):
        box, tenant, reference = uuid4(), uuid4(), uuid4()
        for action in ("mailbox.desired-state.v2.active.1", "mailbox.desired-state.v1.active.01",
            "mailbox.desired-state.v1.archived.1", "mailbox.desired-state.v1.active.0",
            "mailbox.desired-state.v1.active.2147483647", "mailbox.desired-state.v1.active.1\n"):
            with self.subTest(action=action), self.assertRaises(ValueError):
                receipt(action, mailbox_id=box, tenant_id=tenant, request_id=reference)
        for revision in (True, 0, -1, MAX_REVISION+1, "1", 2.5):
            with self.subTest(revision=revision), self.assertRaises(ValueError):
                audit_action("active", revision)
        with self.assertRaises(ValueError):
            audit_id(box, UUID(int=0))
