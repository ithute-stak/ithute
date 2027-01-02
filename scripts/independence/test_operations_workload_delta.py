import json
from copy import deepcopy
import unittest
from uuid import uuid4

from scripts.independence.operations_workload_delta import reconcile, LIMITS, TABLES


def snapshot(records):
    return {("operations", table): sorted(json.dumps(row, sort_keys=True) for row in rows)
            for table, rows in records.items()}


class OperationsThresholdDeltaTests(unittest.TestCase):
    def fixture(self):
        keys = [str(uuid4()) for _ in range(2)]
        tenants = ["tenant-a", "tenant-b"]
        limits = {name: 80 if name != "offline_alert_minutes" else 10 for name in LIMITS}
        old = {table: [{"id": str(uuid4())}] for table in TABLES - {"servers", "audit"}}
        old["servers"] = [dict(id=key, tenant_id=tenant, hostname="same.invalid", **limits)
                          for key, tenant in zip(keys, tenants)]
        old["audit"] = [dict(id=str(uuid4()), server_id=key, reference=key, actor="prior",
                             action="server.register", created_at="2027-01-01")
                        for key in keys]
        approved = [dict(server_id=keys[0], tenant_id=tenants[0], previous=limits,
                         limits=dict(limits, offline_alert_minutes=11), actor="reviewer")]
        new = deepcopy(old)
        new["servers"][0].update(approved[0]["limits"])
        new["audit"].append(dict(id=str(uuid4()), server_id=keys[0], reference=keys[0],
                                 actor="reviewer", action="thresholds.update", created_at="2027-01-02"))
        return old, new, approved

    def test_exact_tenant_bound_change(self):
        old, new, approved = self.fixture()
        self.assertEqual(reconcile(snapshot(old), snapshot(new), approved), 1)

    def test_wrong_tenant_stale_and_duplicate_reviews(self):
        old, new, approved = self.fixture()
        a, b = snapshot(old), snapshot(new)
        for invalid in ([dict(approved[0], tenant_id="tenant-b")],
                        [dict(approved[0], previous=dict(approved[0]["previous"], offline_alert_minutes=9))],
                        [dict(approved[0], limits=approved[0]["previous"])],
                        approved + approved):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    reconcile(a, b, invalid)

    def test_unapproved_server_and_audit_and_history_change(self):
        old, new, approved = self.fixture()
        for change in ("peer", "actor", "old_audit", "sample", "missing", "duplicate"):
            candidate = deepcopy(new)
            if change == "peer":
                candidate["servers"][1]["offline_alert_minutes"] = 11
            elif change == "actor":
                candidate["audit"][-1]["actor"] = "other"
            elif change == "old_audit":
                candidate["audit"][0]["actor"] = "other"
            elif change == "sample":
                candidate["samples"][0]["owner"] = "other"
            elif change == "missing":
                candidate["audit"].pop()
            else:
                candidate["audit"].append(candidate["audit"][-1])
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    reconcile(snapshot(old), snapshot(candidate), approved)


if __name__ == "__main__":
    unittest.main()
