import json
import unittest
from scripts.independence.developer_stage_delta import stage_delta


class DeltaTest(unittest.TestCase):
    def setUp(self):
        self.clients = ("developer", "clients")
        self.audit = ("developer", "audit")
        self.keys = ("developer", "api_keys")
        self.before = {self.clients: [json.dumps({"id": "old"})], self.audit: [], self.keys: []}
        self.receipt = dict(id="staged", tenant_id="tenant", owner_user_id="applicant",
                            client_id="fixture", name="Synthetic client", scopes=["read"],
                            active=False, requested_product="email")
        self.client = {k: v for k, v in self.receipt.items() if k != "requested_product"}
        self.client["product"] = "email"
        self.event = dict(tenant_id="tenant", actor_user_id="operator", resource_id="staged",
                          resource_type="clients", action="stage")
        self.expected = [(self.receipt, "operator", "stage")]

    def after(self):
        return {self.clients: self.before[self.clients] + [json.dumps(self.client)],
                self.audit: [json.dumps(self.event)], self.keys: []}

    def test_exact_delta(self):
        self.assertEqual(stage_delta(self.before, self.after(), self.expected), 1)

    def test_reject_old_record_removal_credential_or_duplicate(self):
        for key in ("delete", "credential", "duplicate"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                after = self.after()
                if key == "delete":
                    after[self.clients].pop(0)
                elif key == "credential":
                    after[self.keys].append(json.dumps({"id": "unexpected"}))
                else:
                    after[self.audit] += after[self.audit]
                stage_delta(self.before, after, self.expected)

    def test_reject_wrong_actor_scope_active_identity(self):
        for field, value in [("actor_user_id", "wrong"), ("scopes", ["write"]),
                             ("active", True), ("id", "wrong")]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                after = self.after()
                if field == "actor_user_id":
                    after[self.audit] = [json.dumps({**self.event, field: value})]
                else:
                    after[self.clients][-1] = json.dumps({**self.client, field: value})
                stage_delta(self.before, after, self.expected)
