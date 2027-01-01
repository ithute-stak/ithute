import copy
import json
import unittest
from uuid import uuid4

from scripts.independence.hardware_reviewed_workload_delta import AUDIT, EQUIPMENT, exact_registrations, expected_id


def rows(*values):
    return [json.dumps(value, sort_keys=True) for value in values]


class ExactRegistrationsTest(unittest.TestCase):
    def setUp(self):
        self.before = {("hardware", t): [] for t in ("accounts", "equipment", "audit", "readings", "incidents")}
        self.before[("hardware", "readings")] = rows({"id": "unchanged", "payload": {"sample": 5}})
        self.after = copy.deepcopy(self.before)
        self.receipts = []
        for _ in range(2):
            tenant, actor, server, audit = map(str, [uuid4(), uuid4(), uuid4(), uuid4()])
            tag, name = "FIXTURE", "Station"
            key = expected_id(tenant, actor, server, tag, name)
            self.receipts.append((dict(tenant_id=tenant, equipment_id=key, server_id=server,
                                       tag=tag, name=name, registered=True, audit_id=audit), actor))
            self.after[EQUIPMENT] += rows(dict(id=key, tenant_id=tenant, server_id=server,
                tag=tag, name=name, retired=False, maintenance_until=None, last_seen=None))
            self.after[AUDIT] += rows(dict(id=audit, equipment_id=key, actor=actor,
                action="register", reference=key, created_at="2026-01-01T00:00:00+00:00"))

    def test_complete_multi_tenant_exact_inserts(self):
        self.assertEqual(exact_registrations(self.before, self.after, self.receipts), 2)

    def test_wrong_tenant_actor_or_asset(self):
        for table, field in ((EQUIPMENT, "tenant_id"), (EQUIPMENT, "server_id"), (AUDIT, "actor"),
                             (AUDIT, "reference")):
            with self.subTest(field=field):
                bad = copy.deepcopy(self.after)
                val = json.loads(bad[table][0])
                val[field] = str(uuid4())
                bad[table][0] = rows(val)[0]
                with self.assertRaises(ValueError):
                    exact_registrations(self.before, bad, self.receipts)

    def test_history_loss_and_unrelated_insert(self):
        for val in ([], rows({"id": "changed"}), self.after[("hardware", "readings")] + rows({"id": "new"})):
            with self.subTest(val=val):
                bad = copy.deepcopy(self.after)
                bad[("hardware", "readings")] = val
                with self.assertRaises(ValueError):
                    exact_registrations(self.before, bad, self.receipts)

    def test_repeated_receipt_or_unexpected_equipment_field(self):
        with self.assertRaises(ValueError):
            exact_registrations(self.before, self.after, self.receipts + self.receipts[:1])
        bad = copy.deepcopy(self.after)
        for changed in (True, 0):
            val = json.loads(self.after[EQUIPMENT][0]); val["retired"] = changed
            bad[EQUIPMENT][0] = rows(val)[0]
            with self.assertRaises(ValueError):
                exact_registrations(self.before, bad, self.receipts)
