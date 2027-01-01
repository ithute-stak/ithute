"""Historical role receipts fail closed on ambiguous or unrelated records."""
from copy import deepcopy
from unittest import TestCase

from ithute_shared.security.receipt import decision_receipt


class DecisionReceipt(TestCase):
    def setUp(self):
        self.row = dict(id="a" * 32, tenant="local", requester="maker",
                        target="staff", role="observer", permissions=["security.inspect"],
                        version=2, expires=1000, status="approved")
        self.history = [
            dict(id=1, at=10, tenant="local", action="role.requested",
                 actor="maker", target="staff", reference="a" * 32),
            dict(id=2, at=11, tenant="local", action="role.approved",
                 actor="reviewer", target="staff", reference="a" * 32),
        ]

    def check(self, row=None, history=None, *, reviewer="reviewer", tenant="local"):
        return decision_receipt("security", tenant, reviewer,
                                self.row if row is None else row,
                                self.history if history is None else history)

    def test_approval_rejection_withdrawal_are_historical(self):
        for role, rights, decision in (("observer", ["security.inspect"], "approved"),
                                       ("observer", ["security.inspect"], "rejected"),
                                       ("", [], "approved")):
            row = self.row | dict(role=role, permissions=rights, status=decision)
            history = deepcopy(self.history)
            history[1]["action"] = "role." + decision
            expected = row | dict(product="security", reviewer="reviewer", decided_at=11)
            self.assertEqual(self.check(row, history), expected)
            self.assertNotIn("current", expected)

    def test_scope_and_independence(self):
        for reviewer in ("maker", "staff", "peer"):
            with self.subTest(reviewer=reviewer), self.assertRaises(ValueError):
                self.check(reviewer=reviewer)
        with self.assertRaises(ValueError):
            self.check(tenant="foreign")

    def test_invalid_request(self):
        for changes in (dict(status="pending"), dict(status="cancelled"),
                        dict(version=True), dict(version=-1), dict(expires=11),
                        dict(target="maker"), dict(id="wrong"), dict(role=""),
                        dict(permissions=["billing.inspect"]),
                        dict(permissions=["security.step_up"]),
                        dict(permissions=["security.inspect", "security.inspect"]),
                        dict(permissions=["security.z", "security.a"])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.check(self.row | changes)

    def test_incomplete_or_conflicting_history(self):
        for bad in ([], self.history[:1], self.history + self.history[-1:],
                    list(reversed(self.history))):
            with self.assertRaises(ValueError):
                self.check(history=bad)
        for changes in (dict(actor="peer"), dict(tenant="foreign"), dict(target="other"),
                        dict(reference="b" * 32), dict(action="role.rejected"),
                        dict(at=9), dict(id=1)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.check(history=[self.history[0], self.history[1] | changes])
