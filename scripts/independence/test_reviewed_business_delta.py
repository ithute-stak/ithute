import copy
import json
import unittest
from uuid import UUID

from scripts.independence.reviewed_business_delta import AUDIT, TICKETS, claim_receipt, reconcile_claims, stage_event

MESSAGES = ("customer_operations", "support_ticket_messages")


class ReviewedBusinessDeltaTests(unittest.TestCase):
    def setUp(self):
        self.before = {TICKETS: [], AUDIT: [], MESSAGES: []}
        self.receipts = []
        for lane in range(2):
            key = str(UUID(int=lane+1))
            review = dict(ticket_id=key, ticket_number=f"MD-20260101-{lane:08X}",
                          tenant_id=f"tenant-{lane}", staff_id=f"staff-{lane}",
                          priority="urgent", revision=1, messages=1)
            self.before[TICKETS].append(json.dumps(dict(
                id=key, ticket_number=review["ticket_number"], tenant_id=review["tenant_id"],
                assigned_to_user_id=None, updated_at="old", priority="urgent",
                status="open", closed_at=None)))
            self.before[AUDIT].append(json.dumps(dict(
                id=f"prior-{lane}", tenant_id=review["tenant_id"],
                actor_user_id=f"owner-{lane}", resource_type="support_ticket",
                resource_id=key, action="support.ticket.create")))
            self.before[MESSAGES].append(json.dumps(dict(
                id=f"message-{lane}", ticket_id=key, body=f"synthetic-{lane}", is_internal=True)))
            self.receipts.append(claim_receipt(review))
        self.after = copy.deepcopy(self.before)
        for index, receipt in enumerate(self.receipts):
            prior = json.loads(self.after[TICKETS][index])
            self.after[TICKETS][index] = json.dumps(prior | {
                "assigned_to_user_id": receipt["staff_id"], "updated_at": "new"})
            self.after[AUDIT].append(json.dumps(dict(
                id=receipt["audit_id"], tenant_id=receipt["tenant_id"],
                actor_user_id=receipt["staff_id"], action="support.ticket.claim",
                resource_type="support_ticket", resource_id=receipt["ticket_id"], created_at="new")))

    def test_two_claims_both_orders(self):
        for receipts in (self.receipts, self.receipts[::-1]):
            self.assertEqual(reconcile_claims(self.before, self.after, receipts), 2)

    def test_missing_duplicate_or_unbound_receipt(self):
        for receipts in (self.receipts[:1], self.receipts * 2,
                         [self.receipts[0] | {"audit_id": "bad"}, self.receipts[1]]):
            with self.assertRaises(AssertionError):
                reconcile_claims(self.before, self.after, receipts)

    def test_wrong_staff_history_message_or_extra_audit(self):
        for table, index, fields in (
            (TICKETS, 0, {"assigned_to_user_id": "foreign"}),
            (AUDIT, 0, {"actor_user_id": "other"}),
            (AUDIT, 2, {"resource_id": "other"}),
            (MESSAGES, 0, {"is_internal": False}),
        ):
            after = copy.deepcopy(self.after)
            after[table][index] = json.dumps(json.loads(after[table][index]) | fields)
            with self.assertRaises(AssertionError):
                reconcile_claims(self.before, after, self.receipts)
        after = copy.deepcopy(self.after)
        after[AUDIT].append(after[AUDIT][-1])
        with self.assertRaises(AssertionError):
            reconcile_claims(self.before, after, self.receipts)

    def test_staged_binding_includes_every_reviewed_field(self):
        base = dict(request_id="r", tenant_id="t", owner_user_id="o", requested_product="email",
                    client_id="fixture", name="Fixture", scopes=["mail.read"])
        original = stage_event(base)
        self.assertEqual(stage_event(dict(reversed(list(base.items())))), original)
        for key, value in base.items():
            changed = base | {key: ["mail.write"] if key == "scopes" else value+"-different"}
            self.assertNotEqual(stage_event(changed), original)
        self.assertEqual(stage_event(base | {"id": "row", "active": True}), original)


if __name__ == "__main__":
    unittest.main()
