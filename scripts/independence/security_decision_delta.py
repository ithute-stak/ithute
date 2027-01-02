"""Whole-store oracle for one reviewed local role decision on disposable records."""
from copy import deepcopy
import json

SCHEMA = "product_login"


def rows(snapshot):
    return {key: [json.loads(row) for row in values] for key, values in snapshot.items()}


def normalized(values):
    return {key: sorted(json.dumps(row, sort_keys=True) for row in entries)
            for key, entries in values.items()}


def verify_decision(before, after, receipt, reviewer, *, approve):
    """All durable differences must arise from the selected decision and its invalidation."""
    original, actual = rows(before), rows(after)
    expected = deepcopy(original)
    def table(name, source=expected):
        return source[(SCHEMA, name)]
    selected = [r for r in table("security_requests") if r["id"] == receipt["id"]]
    assert len(selected) == 1
    row = selected[0]
    assert row["status"] == "pending"
    assert all(receipt[k] == row[k] for k in (
        "id", "tenant", "requester", "target", "role", "permissions", "version", "expires"))
    status = "approved" if approve else "rejected"
    assert receipt["status"] == status and receipt["reviewer"] == reviewer
    assert receipt["product"] == "security"
    assert reviewer not in (row["requester"], row["target"])
    row["status"] = status
    if approve:
        candidates = [a for a in table("accounts") if
                      (a["tenant"], a["subject"]) == (row["tenant"], row["target"])]
        assert len(candidates) == 1
        account = candidates[0]["id"]
        previous = [m for m in table("security_members") if m["account"] == account]
        assert len(previous) <= 1
        assert (previous[0]["version"] if previous else 0) == row["version"]
        table("security_members")[:] = [m for m in table("security_members")
                                         if m["account"] != account]
        table("security_members").append(dict(account=account, role=row["role"],
            permissions=row["permissions"], version=row["version"] + 1))
        for name in ("sessions", "security_devices"):
            table(name)[:] = [r for r in table(name) if r["account"] != account]
        for request in table("security_requests"):
            if (request["status"] == "pending" and request["tenant"] == row["tenant"]
                    and row["target"] in (request["target"], request["requester"])):
                request["status"] = "cancelled"
    old_events = table("security_events")
    events = table("security_events", actual)
    added = [e for e in events if e not in old_events]
    assert len(added) == 1
    event = added[0]
    assert event["id"] > max(e["id"] for e in old_events)
    assert event == dict(id=event["id"], at=receipt["decided_at"], tenant=row["tenant"],
                         actor=reviewer, target=row["target"], reference=row["id"],
                         action="role." + status)
    assert 0 < event["at"] < row["expires"]
    old_events.append(event)
    assert normalized(expected) == normalized(actual), "Unexpected durable decision effects"
