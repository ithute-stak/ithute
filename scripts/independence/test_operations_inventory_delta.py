"""CPU-only exact whole-store reconciliation tests."""
import copy
import json
from unittest import TestCase
from scripts.independence.operations_inventory_delta import exact_delta


class InventoryDelta(TestCase):
    def setUp(self):
        self.receipt = dict(request_id="new", server_id="new", audit_id="event",
                            tenant_id="tenant", name="Fixture", hostname="node.example.invalid",
                            region="lesotho", role="storage", status="disabled")
        self.before = {("operations", name): [] for name in
                       ("accounts", "servers", "audit", "incidents", "samples", "reviews")}
        self.before["operations", "accounts"] = ['{"tenant_id":"tenant"}']
        self.before["operations", "servers"] = ['{"id":"prior"}']
        self.before["operations", "audit"] = ['{"id":"prior-event"}']
        self.after = copy.deepcopy(self.before)
        self.row = dict(id="new", tenant_id="tenant", name="Fixture", hostname="node.example.invalid",
                        region="lesotho", roles_json='["storage"]', status="disabled",
                        public_ip=None, provider=None, notes=None, cpu_alert_percent=90,
                        memory_alert_percent=90, disk_alert_percent=85, offline_alert_minutes=5)
        self.audit = dict(id="event", actor="operator", action="server.register.reviewed",
                          server_id="new", reference="new", created_at="2027-01-01T00:00:00+00:00")
        self.after["operations", "servers"].append(json.dumps(self.row))
        self.after["operations", "audit"].append(json.dumps(self.audit))

    def test_exact_insert_only(self):
        exact_delta(self.before, self.after, self.receipt, "operator")

    def test_every_other_table_and_prior_row_must_be_preserved(self):
        for table in self.before:
            changed = copy.deepcopy(self.after)
            changed[table].append('{"unexpected":true}')
            with self.subTest(table=table), self.assertRaises(AssertionError):
                exact_delta(self.before, changed, self.receipt, "operator")
        for table in ("servers", "audit", "accounts"):
            changed = copy.deepcopy(self.after)
            changed["operations", table].pop(0)
            with self.subTest(prior=table), self.assertRaises(AssertionError):
                exact_delta(self.before, changed, self.receipt, "operator")

    def test_exact_metadata_and_audit(self):
        for key, value in self.row.items():
            changed = copy.deepcopy(self.after)
            changed["operations", "servers"][-1] = json.dumps(dict(self.row, **{key: str(value)+"changed"}))
            with self.subTest(field=key), self.assertRaises(AssertionError):
                exact_delta(self.before, changed, self.receipt, "operator")
        for key, value in self.audit.items():
            if key == "created_at":
                continue
            changed = copy.deepcopy(self.after)
            changed["operations", "audit"][-1] = json.dumps(dict(self.audit, **{key: value+"changed"}))
            with self.subTest(field=key), self.assertRaises(AssertionError):
                exact_delta(self.before, changed, self.receipt, "operator")
