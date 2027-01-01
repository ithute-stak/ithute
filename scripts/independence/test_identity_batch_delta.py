"""Complete synthetic batch oracle; failures cannot earn workload points."""
import copy
import json
import unittest

from scripts.independence.identity_batch_delta import reconcile
from scripts.independence.identity_lifecycle_delta import BASE, SECURED, SCHEMA


def fixture(secured):
    source = {name: [] for name in BASE | (SECURED if secured else set())}
    source["deployment"] = [{"product": "identity"}]
    selected = {}
    for tenant in ("a", "b", "foreign"):
        account = dict(id=tenant+"-prior", tenant=tenant, subject="owner", username="owner",
                       permissions=["identity.read"], active=True, issuer=None, external_id=None,
                       salt="old-"+tenant, digest="old-"+tenant, failures=1, retry=1)
        source["accounts"].append(account)
        source["sessions"].extend(dict(account=account["id"], fingerprint=f"{tenant}-{n}") for n in range(2))
        for purpose in ("register", "recover"):
            key = tenant+"-"+purpose
            source["account_tickets"].append(dict(digest=key, tenant=tenant, purpose=purpose,
                subject="invite" if purpose == "register" else "owner",
                name="new" if purpose == "register" else "owner",
                account=None if purpose == "register" else account["id"], expires=100))
            if tenant != "foreign":
                selected[key] = purpose
        if secured:
            source["security_factors"].append(dict(account=account["id"], reference=tenant))
            source["security_devices"].append(dict(account=account["id"], id=tenant))
            source["security_members"].append(dict(account=account["id"], role="reader", permissions=[], version=1))
            source["security_requests"].append(dict(id=tenant, tenant=tenant, requester="owner", target="peer", status="pending"))
            source["security_events"].append(dict(id=len(source["security_events"])+1, tenant=tenant,
                at=1, action="recover.issued", target="owner", actor="", reference=""))
    if secured:
        source["security_requests"].append(dict(id="completed", tenant="a", requester="owner", target="peer", status="approved"))
    target = copy.deepcopy(source)
    target["account_tickets"] = [r for r in source["account_tickets"] if r["digest"] not in selected]
    for tenant in ("a", "b"):
        old = next(r for r in target["accounts"] if r["tenant"] == tenant)
        old.update(salt="replacement-"+tenant, digest="replacement-"+tenant, failures=0, retry=0)
        target["accounts"].append(dict(id=tenant+"-new", tenant=tenant, subject="invite", username="new",
            permissions=[], active=True, issuer=None, external_id=None, salt="new-salt", digest="new-digest",
            retry=0, failures=0))
        target["sessions"] = [r for r in target["sessions"] if r["account"] != old["id"]]
        if secured:
            target["security_devices"] = [r for r in target["security_devices"] if r["account"] != old["id"]]
            next(r for r in target["security_requests"] if r["id"] == tenant)["status"] = "cancelled"
            for subject,purpose in (("invite","register"), ("owner","recover")):
                target["security_events"].append(dict(id=len(target["security_events"])+1,
                    tenant=tenant, at=20, target=subject, action=purpose+".completed", actor="", reference=""))
    return source, target, selected


def snapshot(tables):
    return {(SCHEMA, name): [json.dumps(row, sort_keys=True) for row in values] for name, values in tables.items()}


class BatchDelta(unittest.TestCase):
    def test_both_modes_exact_and_order_independent(self):
        for secured in (False, True):
            before, after, selected = fixture(secured)
            expected = {(tenant, subject): tenant+suffix for tenant in ("a", "b") for subject,suffix in (("owner","-prior"), ("invite","-new"))}
            for table in after.values():
                table.reverse()
            self.assertEqual(reconcile(snapshot(before), snapshot(after), selected, secured=secured), expected)

    def test_reject_cross_tenant_or_stale_session(self):
        changes = (
            lambda x: x["accounts"][2].update(permissions=[]),
            lambda x: x["accounts"][0].update(tenant="foreign"),
            lambda x: x["sessions"].append({"account": "a-prior", "fingerprint": "a-0"}),
            lambda x: x["sessions"].pop(),
            lambda x: x["account_tickets"].pop(),
            lambda x: x["security_requests"][2].update(status="cancelled"),
            lambda x: x["security_requests"][3].update(status="cancelled"),
        )
        for change in changes:
            before, after, selected = fixture(True)
            change(after)
            with self.assertRaises(ValueError):
                reconcile(snapshot(before), snapshot(after), selected, secured=True)

    def test_reject_extra_grants_or_duplicate_or_retained_password(self):
        for mutate in (
            lambda x: x["accounts"][-1].update(permissions=["identity.read"]),
            lambda x: x["accounts"][-1].update(id=x["accounts"][0]["id"]),
            lambda x: x["accounts"][0].update(salt="old-a"),
            lambda x: x["accounts"][0].update(digest="old-a"),
            lambda x: x["accounts"][0].update(retry=5),
            lambda x: x["accounts"].append(copy.deepcopy(x["accounts"][-1])),
        ):
            before, after, selected = fixture(False)
            mutate(after)
            with self.assertRaises(ValueError):
                reconcile(snapshot(before), snapshot(after), selected, secured=False)

    def test_reject_history_or_authority_changes(self):
        for mutate in (
            lambda x: x["security_events"][0].update(action="changed"),
            lambda x: x["security_events"][-1].update(tenant="foreign"),
            lambda x: x["security_events"][-1].update(at=100),
            lambda x: x["security_events"][-1].update(actor="unexpected"),
            lambda x: x["security_events"].pop(),
            lambda x: x["security_events"].append(copy.deepcopy(x["security_events"][-1])),
            lambda x: x["security_factors"].pop(),
            lambda x: x["security_members"].pop(),
            lambda x: x["security_devices"].pop(),
            lambda x: x.pop("flows"),
        ):
            before, after, selected = fixture(True)
            mutate(after)
            with self.assertRaises(ValueError):
                reconcile(snapshot(before), snapshot(after), selected, secured=True)

    def test_reject_unreviewed_or_missing_ticket(self):
        before, after, selected = fixture(False)
        for bad in ({}, dict(selected, missing="register"), dict(selected, **{"a-register":"recover"})):
            with self.assertRaises(ValueError):
                reconcile(snapshot(before), snapshot(after), bad, secured=False)


if __name__ == "__main__":
    unittest.main()
