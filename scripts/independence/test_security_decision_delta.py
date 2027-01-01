from copy import deepcopy
import json
import unittest

from scripts.independence.security_decision_delta import verify_decision


def snapshot(tables):
    return {("product_login", name): [json.dumps(row) for row in rows]
            for name, rows in tables.items()}


class DecisionDelta(unittest.TestCase):
    def fixture(self, approve):
        subject = dict(id="local-id", tenant="local", subject="staff")
        other = dict(id="foreign-id", tenant="foreign", subject="staff")
        request = dict(id="a"*32, tenant="local", requester="maker", target="staff",
                       role="observer", permissions=["security.inspect"], version=0,
                       expires=99, status="pending")
        independent = request | dict(id="b"*32, tenant="foreign")
        sibling = request | dict(id="c"*32)
        event = dict(id=1, at=10, tenant="local", actor="maker", target="staff",
                     reference=request["id"], action="role.requested")
        before = dict(accounts=[subject, other], sessions=[{"account": a["id"]} for a in (subject, other)],
                      security_devices=[{"account": a["id"]} for a in (subject, other)],
                      security_members=[], security_requests=[request, independent, sibling],
                      security_events=[event], deployment=[{"product": "security"}],
                      security_factors=[{"account": "local-id", "last_step": 3}])
        after = deepcopy(before)
        status = "approved" if approve else "rejected"
        after["security_requests"][0]["status"] = status
        added = event | dict(id=2, at=20, actor="reviewer", action="role."+status)
        after["security_events"].append(added)
        if approve:
            after["security_requests"][2]["status"] = "cancelled"
            after["sessions"].pop(0)
            after["security_devices"].pop(0)
            after["security_members"].append(dict(account="local-id", role="observer",
                permissions=["security.inspect"], version=1))
        receipt = request | dict(product="security", reviewer="reviewer", status=status, decided_at=20)
        return before, after, receipt

    def test_approval_and_rejection(self):
        for approve in (False, True):
            before, after, receipt = self.fixture(approve)
            verify_decision(snapshot(before), snapshot(after), receipt, "reviewer", approve=approve)

    def test_denies_unrelated_changes_and_history_drift(self):
        for table in ("accounts", "sessions", "security_devices", "security_members",
                      "security_requests", "security_events", "security_factors", "deployment"):
            before, after, receipt = self.fixture(True)
            after[table].pop()
            with self.subTest(table=table), self.assertRaises(AssertionError):
                verify_decision(snapshot(before), snapshot(after), receipt, "reviewer", approve=True)

    def test_denies_wrong_request_or_reviewer_or_role(self):
        before, after, receipt = self.fixture(True)
        for wrong in (dict(reviewer="peer"), dict(role="changed"), dict(id="b"*32),
                      dict(status="rejected"), dict(version=1)):
            with self.subTest(wrong=wrong), self.assertRaises(AssertionError):
                verify_decision(snapshot(before), snapshot(after), receipt | wrong, "reviewer", approve=True)
