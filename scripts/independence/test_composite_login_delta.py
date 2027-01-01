"""Negative cases for the composite recovery oracle. Synthetic JSON only."""
import copy
import json
import unittest

from scripts.independence.composite_login_delta import reconcile_retired, validate_inventory
from scripts.independence.workload_archive import validate_partial_snapshot


def fixture(secured):
    actor = [
        {"id": "a", "tenant": "tenant", "subject": "maker", "permissions": ["guard.request"]},
        {"id": "b", "tenant": "tenant", "subject": "reviewer", "permissions": ["guard.review"]},
        {"id": "c", "tenant": "tenant", "subject": "writer", "permissions": ["billing.read"]},
    ]
    tables = {"deployment": [{"product": "billing"}], "accounts": actor, "sessions": [], "flows": []}
    if secured:
        tables.update(security_devices=[], security_factors=[
            {"account": key, "reference": "fixture", "last_step": 1, "failures": 1, "retry": 0}
            for key in "abc"], security_members=[
                {"account": "c", "role": "fixture-reviewer", "permissions": ["billing.manage"], "version": 1}],
            security_requests=[{"id": "request", "tenant": "tenant", "requester": "maker",
                "target": "writer", "status": "approved", "role": "fixture-reviewer",
                "permissions": ["billing.manage"], "version": 0, "expires": 100}],
            security_events=[{"id": i, "tenant": "tenant", "actor": person, "target": "writer",
                "action": action, "reference": "request", "at": 1}
                for i, person, action in ((1, "maker", "role.requested"), (2, "reviewer", "role.approved"))])
    return tables


def snap(tables):
    return {("product_login", key): sorted(json.dumps(row, sort_keys=True) for row in rows)
            for key, rows in tables.items()}


def final_fixture():
    before = fixture(True)
    after = copy.deepcopy(before)
    for factor in after["security_factors"]:
        factor["last_step"] = 2
    after["security_events"].append({"id": 3, "tenant": "tenant", "actor": "writer",
        "target": "", "reference": "", "action": "session.logout", "at": 2})
    return before, after


class CompositeLoginDeltaTest(unittest.TestCase):
    def reconcile(self, before, after, *, secured):
        return reconcile_retired(snap(before), snap(after), product="billing",
            secured=secured, actors=3, reviewers=1, last_step=2 if secured else None,
            expected_events=[("tenant", "writer", "session.logout")] if secured else ())

    def test_complete_unsecured_and_secured_retired(self):
        self.assertEqual(self.reconcile(fixture(False), fixture(False), secured=False), 0)
        self.assertEqual(self.reconcile(*final_fixture(), secured=True), 1)

    def test_one_omitted_account_archive_quarantine_exact(self):
        before = fixture(True)
        after = copy.deepcopy(before)
        after["accounts"] = []
        validate_partial_snapshot(snap(before), snap(after), ("product_login", "accounts"))
        with self.assertRaisesRegex(ValueError, "actor inventory"):
            validate_inventory(snap(after), "billing", secured=True, actors=3, reviewers=1)
        after["security_factors"].pop()
        with self.assertRaises(AssertionError):
            validate_partial_snapshot(snap(before), snap(after), ("product_login", "accounts"))

    def test_immutable_account_and_policy(self):
        for table, field, wrong in (("accounts", "permissions", ["billing.manage"]),
                                    ("security_members", "role", "other"),
                                    ("security_requests", "status", "pending")):
            before, after = final_fixture()
            after[table][-1][field] = wrong
            with self.subTest(table=table), self.assertRaises(ValueError):
                self.reconcile(before, after, secured=True)

    def test_active_sessions_and_unexpected_schema_never_accepted(self):
        for key in ("sessions", "flows", "security_devices", "new_table"):
            before, after = final_fixture()
            after[key] = [{"id": "transient"}]
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.reconcile(before, after, secured=True)

    def test_missing_factor_or_same_counter_or_reassigned_reference(self):
        for field, value in (("last_step", 1), ("reference", "wrong"), ("failures", 0), ("retry", 10)):
            before, after = final_fixture()
            after["security_factors"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.reconcile(before, after, secured=True)

    def test_missing_wrong_duplicate_or_rewound_events(self):
        for mutate in (
            lambda rows: rows.pop(),
            lambda rows: rows[-1].update(actor="maker"),
            lambda rows: rows[-1].update(id=2),
            lambda rows: rows[-1].update(id=0),
            lambda rows: rows[0].update(at=2),
            lambda rows: rows[-1].update(target="other"),
        ):
            before, after = final_fixture()
            mutate(after["security_events"])
            with self.assertRaises(ValueError):
                self.reconcile(before, after, secured=True)

    def test_approval_must_be_distinct_and_scoped(self):
        before, after = final_fixture()
        for data in (before, after):
            data["security_events"][1]["actor"] = "maker"
        with self.assertRaisesRegex(ValueError, "independent approval"):
            self.reconcile(before, after, secured=True)


if __name__ == "__main__":
    unittest.main()
