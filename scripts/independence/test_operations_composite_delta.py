import json
import unittest
from copy import deepcopy
from uuid import uuid4

from scripts.independence.operations_composite_delta import reconcile


class CompositeOperationsTests(unittest.TestCase):
    def setUp(self):
        self.ids = {name: str(uuid4()) for name in ("server", "tenant", "incident", "actor", "other")}
        i = self.ids
        self.limits = dict(cpu_alert_percent=80, memory_alert_percent=81,
                           disk_alert_percent=82, offline_alert_minutes=6)
        self.before = {
            "accounts": [{"tenant_id": i["tenant"]}],
            "servers": [dict(id=i["server"], tenant_id=i["tenant"], name="fixture",
                             **dict(self.limits, offline_alert_minutes=5))],
            "incidents": [dict(id=i["incident"], server_id=i["server"], status="open", resolved_at=None)],
            "samples": [{"server_id": i["server"], "evidence": {"synthetic": True}}],
            "reviews": [{"server_id": i["server"], "request_id": str(uuid4()), "kind": "agent.ping"}],
            "audit": [dict(id=str(uuid4()), server_id=i["server"], reference=i["incident"],
                           action="incident.open", actor=i["actor"])],
        }
        self.after = deepcopy(self.before)
        self.after["servers"][0].update(self.limits)
        self.after["incidents"][0]["status"] = "acknowledged"
        for reference, action in ((i["incident"], "incident.acknowledge"), (i["server"], "thresholds.update")):
            self.after["audit"].append(dict(id=str(uuid4()), server_id=i["server"], reference=reference,
                                            action=action, actor=i["actor"]))
        self.expected = [dict(server=i["server"], incident=i["incident"], tenant=i["tenant"],
                              limits=self.limits, ack_actor=i["actor"], threshold_actor=i["actor"])]

    def encode(self, rows):
        return {("operations", key): [json.dumps(row, sort_keys=True) for row in value]
                for key, value in rows.items()}

    def compare(self):
        return reconcile(self.encode(self.before), self.encode(self.after), self.expected)

    def test_exact(self):
        self.assertEqual(self.compare(), 2)

    def test_wrong_owner(self):
        self.expected[0]["tenant"] = self.ids["other"]
        with self.assertRaises(ValueError):
            self.compare()

    def test_wrong_actor(self):
        self.after["audit"][-1]["actor"] = self.ids["other"]
        with self.assertRaises(ValueError):
            self.compare()

    def test_duplicate_review(self):
        self.expected.append(self.expected[0])
        with self.assertRaises(ValueError):
            self.compare()

    def test_prior_sample_changed(self):
        self.after["samples"][0]["evidence"]["synthetic"] = False
        with self.assertRaises(ValueError):
            self.compare()

    def test_prior_audit_changed(self):
        self.after["audit"][0]["actor"] = self.ids["other"]
        with self.assertRaises(ValueError):
            self.compare()

    def test_extra_threshold(self):
        self.after["servers"][0]["cpu_alert_percent"] += 1
        with self.assertRaises(ValueError):
            self.compare()

    def test_missing_review(self):
        self.after["reviews"].clear()
        with self.assertRaises(ValueError):
            self.compare()


if __name__ == "__main__":
    unittest.main()
