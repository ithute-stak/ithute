"""Positive and negative exact-only reconciliation tests (no services)."""
import copy
import json
import unittest

from scripts.independence.identity_lifecycle_delta import BASE, SECURED, SCHEMA, validate_redemption


def fixture(purpose, secured):
    account = dict(id="operator-id", tenant="a", subject="operator", username="operator", permissions=["identity.read"], active=True,
                   issuer=None, external_id=None, salt="old-salt", digest="old-digest", failures=1, retry=0)
    foreign = dict(account, id="foreign-id", tenant="b")
    source = {table: [] for table in BASE | (SECURED if secured else set())}
    source.update(accounts=[account, foreign], deployment=[{"product": "identity"}],
                  sessions=[{"account": "operator-id", "fingerprint": "same"}, {"account": "foreign-id", "fingerprint": "foreign"}])
    ticket = dict(digest="fixture-digest", purpose=purpose, tenant="a", subject="new" if purpose == "register" else "operator",
                  name="new" if purpose == "register" else "operator", account=None if purpose == "register" else "operator-id", expires=10)
    source["account_tickets"] = [ticket, dict(ticket, digest="foreign-ticket", tenant="b")]
    if secured:
        source["security_events"] = [dict(id=1, tenant="b", action="recover.issued", target="operator", actor="", reference="")]
        source["security_devices"] = [{"account": "operator-id"}, {"account": "foreign-id"}]
        source["security_factors"] = [{"account": "operator-id", "reference": "fixture"}]
        source["security_requests"] = [dict(id="a", tenant="a", requester="operator", target="peer", status="pending"),
                                       dict(id="b", tenant="b", requester="operator", target="peer", status="pending")]
    target = copy.deepcopy(source)
    target["account_tickets"].pop(0)
    if purpose == "register":
        target["accounts"].append(dict(account, id="new-id", subject="new", username="new", permissions=[], salt="new-salt", digest="new-digest", failures=0))
    else:
        target["accounts"][0].update(salt="new-salt", digest="new-digest", failures=0)
        target["sessions"].pop(0)
        if secured:
            target["security_devices"].pop(0)
            target["security_requests"][0]["status"] = "cancelled"
    if secured:
        target["security_events"].append(dict(id=2, tenant="a", action=purpose+".completed", actor="", reference="", target=ticket["subject"]))
    return source, target


def snapshot(x):
    return {(SCHEMA, table): [json.dumps(row, sort_keys=True) for row in rows] for table, rows in x.items()}


class LifecycleDelta(unittest.TestCase):
    def test_exact_registration_and_recovery_in_both_modes(self):
        for secured in (False, True):
            for purpose in ("register", "recover"):
                before, after = fixture(purpose, secured)
                self.assertEqual(validate_redemption(snapshot(before), snapshot(after), "fixture-digest", purpose, secured),
                                 "new-id" if purpose == "register" else "operator-id")

    def test_rejects_wrong_grant_owner_session_or_audit(self):
        changes = [lambda x: x["accounts"][0].update(permissions=["identity.manage"]),
                   lambda x: x["accounts"][1].update(tenant="a"),
                   lambda x: x["sessions"].clear(),
                   lambda x: x["security_events"][1].update(tenant="b"),
                   lambda x: x["security_factors"].clear(),
                   lambda x: x["security_requests"][1].update(status="cancelled"),
                   lambda x: x["account_tickets"].clear(),
                   lambda x: x["security_events"].pop(0)]
        for change in changes:
            before, after = fixture("recover", True)
            change(after)
            with self.assertRaises(ValueError):
                validate_redemption(snapshot(before), snapshot(after), "fixture-digest", "recover", True)

    def test_rejects_added_privilege_duplicate_invitation_and_missing_table(self):
        for change in (lambda x: x["accounts"][-1].update(permissions=["identity.read"]),
                       lambda x: x["accounts"].append(copy.deepcopy(x["accounts"][-1])),
                       lambda x: x.pop("flows")):
            before, after = fixture("register", False)
            change(after)
            with self.assertRaises(ValueError):
                validate_redemption(snapshot(before), snapshot(after), "fixture-digest", "register", False)


if __name__ == '__main__':
    unittest.main()
