import copy
import json
import unittest

from scripts.independence.customer_claim_delta import exact_delta


class ClaimDeltaTests(unittest.TestCase):
    def setUp(self):
        schema = "customer_operations"
        self.tickets = (schema, "support_tickets")
        self.audit = (schema, "audit")
        self.notes = (schema, "support_ticket_messages")
        self.receipt = dict(ticket_id="target", tenant_id="tenant", staff_id="operator",
                            audit_id="event", assigned=True, ticket_number="MD-20261230-ABCDEF12",
                            priority="urgent", revision=1, messages=1)
        self.before = {
            self.tickets: [json.dumps(dict(id="target", assigned_to_user_id=None,
                                           updated_at="old", tenant_id="tenant", priority="urgent",
                                           ticket_number="MD-20261230-ABCDEF12", status="open", closed_at=None)),
                           json.dumps(dict(id="foreign", assigned_to_user_id=None,
                                           updated_at="old", tenant_id="foreign"))],
            self.audit: [json.dumps(dict(id="prior", actor_user_id="owner", tenant_id="tenant",
                                        resource_type="support_ticket", resource_id="target",
                                        action="support.ticket.create"))],
            self.notes: [json.dumps(dict(id="note", ticket_id="target", is_internal=True, body="Synthetic"))],
        }
        self.after = copy.deepcopy(self.before)
        self.after[self.tickets][0] = json.dumps(
            json.loads(self.before[self.tickets][0]) | dict(
                assigned_to_user_id="operator", updated_at="new"))
        self.after[self.audit].append(json.dumps(dict(
            id="event", actor_user_id="operator", tenant_id="tenant",
            action="support.ticket.claim", resource_type="support_ticket",
            resource_id="target", created_at="new")))

    def changed(self, key, index, **fields):
        result = copy.deepcopy(self.after)
        result[key][index] = json.dumps(json.loads(result[key][index]) | fields)
        return result

    def test_one_exact_claim_is_accepted(self):
        exact_delta(self.before, self.after, self.receipt)

    def test_wrong_or_additional_ticket_changes_rejected(self):
        for changed in [
            self.changed(self.tickets, 0, assigned_to_user_id="another"),
            self.changed(self.tickets, 0, priority="low"),
            self.changed(self.tickets, 1, assigned_to_user_id="operator"),
            self.changed(self.notes, 0, is_internal=False),
        ]:
            with self.assertRaises(AssertionError):
                exact_delta(self.before, changed, self.receipt)

    def test_rewritten_history_or_wrong_claim_binding_rejected(self):
        for changed in [
            self.changed(self.audit, 0, actor_user_id="operator"),
            self.changed(self.audit, 1, tenant_id="foreign"),
            self.changed(self.audit, 1, resource_id="foreign"),
        ]:
            with self.assertRaises(AssertionError):
                exact_delta(self.before, changed, self.receipt)
        duplicated = copy.deepcopy(self.after)
        duplicated[self.audit].append(duplicated[self.audit][-1])
        with self.assertRaises(AssertionError):
            exact_delta(self.before, duplicated, self.receipt)


    def test_receipt_must_describe_the_actual_before_snapshot(self):
        for changed in [
            {"tenant_id": "foreign"}, {"ticket_number": "other"},
            {"priority": "low"}, {"revision": 2}, {"messages": 3},
            {"assigned": False},
        ]:
            with self.assertRaises(AssertionError):
                exact_delta(self.before, self.after, self.receipt | changed)
