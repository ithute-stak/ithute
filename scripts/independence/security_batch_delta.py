"""Whole-store reconciliation for independent synthetic role-review batches."""
from copy import deepcopy

from .security_decision_delta import rows, normalized, SCHEMA


def reconcile_decisions(before, after, selections, receipts):
    """Require every selected request, exact decision effects, and nothing else.

    selections maps request ID to (reviewer, approve). Receipts are independently
    obtained from the product's read-only historical API after actual decisions.
    """
    original, actual = rows(before), rows(after)
    if original.keys() != actual.keys() or not selections or len(receipts) != len(selections):
        raise ValueError("Incomplete reviewed security batch")
    expected = deepcopy(original)
    def table(name, source=expected):
        return source[(SCHEMA, name)]
    keys = [receipt["id"] for receipt in receipts]
    if len(set(keys)) != len(keys) or set(keys) != set(selections):
        raise ValueError("Missing or duplicate decision receipt")
    changed_owners = set()
    approved_scopes = set()
    old_events = {e["id"]: e for e in table("security_events")}
    new_events = [e for e in table("security_events", actual) if e["id"] not in old_events]
    if len(new_events) != len(selections) or len({e["id"] for e in new_events}) != len(new_events):
        raise ValueError("Missing or duplicate decision audit")
    for receipt in receipts:
        reviewer, approve = selections[receipt["id"]]
        status = "approved" if approve else "rejected"
        candidates = [r for r in table("security_requests") if r["id"] == receipt["id"]]
        if len(candidates) != 1:
            raise ValueError("Unknown reviewed request")
        row = candidates[0]
        if (row["status"] != "pending" or receipt["status"] != status
                or receipt["reviewer"] != reviewer or receipt["product"] != "security"
                or reviewer in (row["requester"], row["target"])
                or any(receipt[k] != row[k] for k in
                       ("id","tenant","requester","target","role","permissions","version","expires"))):
            raise ValueError("Incorrect scoped role decision")
        audit = [e for e in new_events if e["reference"] == row["id"]]
        if len(audit) != 1:
            raise ValueError("Missing or duplicate role decision audit")
        event = audit[0]
        if (event != dict(id=event["id"], at=receipt["decided_at"], tenant=row["tenant"],
                          actor=reviewer, target=row["target"], reference=row["id"],
                          action="role."+status)
                or not 0 < event["at"] < row["expires"]
                or event["id"] <= max(old_events, default=0)):
            raise ValueError("Unexpected role audit")
        row["status"] = status
        if approve:
            scope = row["tenant"], row["target"]
            accounts = [a for a in table("accounts") if (a["tenant"], a["subject"]) == scope]
            if len(accounts) != 1 or not accounts[0]["active"] or scope in approved_scopes:
                raise ValueError("Conflicting reviewed member")
            approved_scopes.add(scope)
            account = accounts[0]["id"]
            changed_owners.add(account)
            members = [m for m in table("security_members") if m["account"] == account]
            if len(members) > 1 or (members[0]["version"] if members else 0) != row["version"]:
                raise ValueError("Stale reviewed role version")
            table("security_members")[:] = [m for m in table("security_members") if m["account"] != account]
            table("security_members").append(dict(account=account, role=row["role"],
                         permissions=row["permissions"], version=row["version"]+1))
        table("security_events").append(event)
    # Approval invalidates only the approved target's sessions and devices and
    # pending authority in that tenant, including withdrawals.
    for name in ("sessions", "security_devices"):
        table(name)[:] = [r for r in table(name) if r["account"] not in changed_owners]
    for row in table("security_requests"):
        if row["status"] == "pending" and any(
            (row["tenant"], r) in approved_scopes for r in (row["requester"], row["target"])
        ):
            row["status"] = "cancelled"
    if normalized(expected) != normalized(actual):
        raise ValueError("Unreviewed security state changed")
    return changed_owners
