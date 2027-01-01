"""Negative and positive coverage for multi-tenant role decision reconciliation."""
import copy
import json
import unittest

from scripts.independence.security_batch_delta import reconcile_decisions


def fixture():
    names = ("accounts", "deployment", "sessions", "flows", "security_events",
             "security_requests", "security_members", "security_devices", "security_factors")
    before = {name: [] for name in names}
    before["deployment"] = [{"product": "security"}]
    requested, receipts = {}, []
    for tenant in ("a","b"):
        for n, (role, approve, previous) in enumerate((("observer",True,False), ("",True,True), ("observer",False,False))):
            owner = f"target-{n}"
            account = tenant+"-"+owner
            before["accounts"].append(dict(id=account, tenant=tenant, subject=owner, active=True))
            before["sessions"].append(dict(account=account, fingerprint=account))
            before["security_devices"].append(dict(account=account, id=account))
            if previous:
                before["security_members"].append(dict(account=account, role="observer", permissions=["security.inspect"], version=1))
            row = dict(id=tenant+"-req-"+str(n), tenant=tenant, requester="maker", target=owner,
                       role=role, permissions=["security.inspect"] if role else [], version=int(previous),
                       expires=100, status="pending")
            before["security_requests"].append(row)
            requested[row["id"]] = ("reviewer",approve)
            receipts.append(dict(row, product="security", reviewer="reviewer",
                                 decided_at=3, status="approved" if approve else "rejected"))
        before["security_requests"].append(dict(id=tenant+"-untouched", tenant=tenant,
                     requester="target-0", target="other", role="observer", permissions=["security.inspect"],
                     version=0, expires=100, status="pending"))
    before["security_requests"].append(dict(id="foreign", tenant="foreign", requester="target-0", target="other",
                     role="observer", permissions=["security.inspect"], version=0, expires=100, status="pending"))
    before["security_events"].append(dict(id=1, tenant="foreign", at=1, action="role.requested",
                                          actor="maker", target="target-0", reference="foreign"))
    after = copy.deepcopy(before)
    approved = set()
    for receipt in receipts:
        row = next(r for r in after["security_requests"] if r["id"] == receipt["id"])
        row["status"] = receipt["status"]
        after["security_events"].append(dict(id=len(after["security_events"])+1, at=3,
             tenant=row["tenant"], actor="reviewer", target=row["target"], reference=row["id"],
             action="role."+row["status"]))
        if row["status"] == "approved":
            owner = row["tenant"]+"-"+row["target"]
            approved.add(owner)
            after["security_members"] = [m for m in after["security_members"] if m["account"] != owner]
            after["security_members"].append(dict(account=owner, role=row["role"], permissions=row["permissions"],
                                                   version=row["version"]+1))
    for name in ("sessions","security_devices"):
        after[name] = [row for row in after[name] if row["account"] not in approved]
    for row in after["security_requests"]:
        if row["id"].endswith("untouched"):
            row["status"] = "cancelled"
    return before,after,requested,receipts,approved


def snap(x):
    return {("product_login", n): [json.dumps(row,sort_keys=True) for row in vals] for n,vals in x.items()}


class SecurityBatch(unittest.TestCase):
    def test_grants_withdrawals_rejections_in_both_tenants(self):
        a,b,selected,receipts,approved = fixture()
        self.assertEqual(reconcile_decisions(snap(a),snap(b),selected,list(reversed(receipts))),approved)

    def test_denies_loss_or_wrong_role_version_or_account(self):
        for change in (
            lambda b: b["security_members"][0].update(version=9),
            lambda b: b["security_members"][0].update(permissions=["security.manage"]),
            lambda b: b["security_members"].pop(),
            lambda b: b["accounts"][0].update(active=False),
            lambda b: b["sessions"].clear(),
            lambda b: b["security_devices"].clear(),
            lambda b: b["security_events"][0].update(target="wrong"),
            lambda b: b["security_requests"][-1].update(status="cancelled"),
        ):
            a,b,selected,receipts,_ = fixture()
            change(b)
            with self.assertRaises(ValueError):
                reconcile_decisions(snap(a),snap(b),selected,receipts)

    def test_denies_wrong_receipt_and_partial_batch(self):
        for mutate in (
            lambda r: r.pop(),
            lambda r: r.append(copy.deepcopy(r[0])),
            lambda r: r[0].update(reviewer="maker"),
            lambda r: r[0].update(tenant="b"),
            lambda r: r[0].update(status="rejected"),
            lambda r: r[0].update(decided_at=99),
        ):
            a,b,selected,receipts,_ = fixture()
            mutate(receipts)
            with self.assertRaises(ValueError):
                reconcile_decisions(snap(a),snap(b),selected,receipts)


if __name__ == "__main__":
    unittest.main()
