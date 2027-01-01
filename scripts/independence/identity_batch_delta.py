"""Reconcile the complete synthetic account store after concurrent redemption.

The caller supplies only selected ticket fingerprints, never raw tickets or
passwords. Neither snapshots nor account secrets are emitted by this oracle.
"""
from collections import Counter
from copy import deepcopy
import json

from .identity_lifecycle_delta import BASE, SECURED, SCHEMA, rows


def same(actual, expected, reason):
    def canonical(values):
        return Counter(json.dumps(v, sort_keys=True, allow_nan=False) for v in values)
    if canonical(actual) != canonical(expected):
        raise ValueError(reason)


def reconcile(before, after, selected, *, secured):
    """Require exactly the selected invitations/recoveries, no other changes."""
    required = BASE | (SECURED if secured else set())
    if before.keys() != after.keys() or not {(SCHEMA, t) for t in required} <= before.keys():
        raise ValueError("Incomplete identity snapshot")
    if (not isinstance(selected, dict) or not selected
            or any(not isinstance(d, str) or not d for d in selected)
            or set(selected.values()) - {"register", "recover"}):
        raise ValueError("Invalid reviewed ticket selection")
    tickets = rows(before, "account_tickets")
    chosen = [r for r in tickets if r["digest"] in selected]
    scopes = {(r["tenant"], r["subject"]) for r in chosen}
    if (len(chosen) != len(selected) or len(scopes) != len(chosen)
            or any(selected[r["digest"]] != r["purpose"] for r in chosen)):
        raise ValueError("Missing or conflicting reviewed ticket")
    same(rows(after, "account_tickets"), [r for r in tickets if r["digest"] not in selected],
         "Unreviewed ticket changed")
    prior, actual = rows(before, "accounts"), rows(after, "accounts")
    old_ids = {r["id"] for r in prior}
    if len(old_ids) != len(prior) or len({r["id"] for r in actual}) != len(actual):
        raise ValueError("Duplicate account ID")
    recovered = {r["account"] for r in chosen if r["purpose"] == "recover"}
    if None in recovered or len(recovered) != sum(r["purpose"] == "recover" for r in chosen):
        raise ValueError("Conflicting recovery owners")
    expected = [r for r in prior if r["id"] not in recovered]
    result = {}
    for ticket in chosen:
        scope = ticket["tenant"], ticket["subject"]
        found = [r for r in actual if (r["tenant"], r["subject"]) == scope]
        if len(found) != 1:
            raise ValueError("Incorrect owner")
        account = found[0]
        if (not isinstance(account["salt"], str) or not account["salt"]
                or not isinstance(account["digest"], str) or not account["digest"]
                or account["failures"] != 0 or account["retry"] != 0):
            raise ValueError("Invalid local password state")
        if ticket["purpose"] == "register":
            if (ticket["account"] is not None or account["id"] in old_ids
                    or any((r["tenant"], r["subject"]) == scope for r in prior)):
                raise ValueError("Invitation replaced existing identity")
            want = dict(tenant=scope[0], subject=scope[1], username=ticket["name"],
                        permissions=[], active=True, issuer=None, external_id=None)
            if any(account[k] != v for k, v in want.items()):
                raise ValueError("Invitation granted unexpected authority")
        else:
            matches = [r for r in prior if r["id"] == ticket["account"]]
            if len(matches) != 1 or account["id"] != ticket["account"]:
                raise ValueError("Recovery replaced identity")
            old = matches[0]
            if (not old["active"] or (old["tenant"], old["subject"]) != scope
                    or old["username"] != ticket["name"]
                    or account["salt"] == old["salt"] or account["digest"] == old["digest"]
                    or any(account[k] != v for k, v in old.items()
                           if k not in {"salt", "digest", "failures", "retry"})):
                raise ValueError("Recovery changed ownership or retained old password state")
        expected.append(account)
        result[scope] = account["id"]
    same(actual, expected, "Unreviewed account changed")
    same(rows(after, "sessions"), [r for r in rows(before, "sessions") if r["account"] not in recovered],
         "Incorrect scoped session invalidation")
    changed = {"accounts", "account_tickets", "sessions"}
    if secured:
        same(rows(after, "security_devices"),
             [r for r in rows(before, "security_devices") if r["account"] not in recovered],
             "Incorrect scoped device invalidation")
        recovering = {(r["tenant"], r["subject"]) for r in chosen if r["purpose"] == "recover"}
        requests = deepcopy(rows(before, "security_requests"))
        for row in requests:
            if row["status"] == "pending" and (
                (row["tenant"], row["requester"]) in recovering or
                (row["tenant"], row["target"]) in recovering
            ):
                row["status"] = "cancelled"
        same(rows(after, "security_requests"), requests, "Incorrect pending review cancellation")
        old_events, all_events = rows(before, "security_events"), rows(after, "security_events")
        event_ids = {r["id"] for r in old_events}
        if len({r["id"] for r in all_events}) != len(all_events):
            raise ValueError("Duplicate audit ID")
        same([r for r in all_events if r["id"] in event_ids], old_events, "Previous audit changed")
        new = [r for r in all_events if r["id"] not in event_ids]
        expected_events = Counter((r["tenant"], r["subject"], r["purpose"] + ".completed") for r in chosen)
        actual_events = Counter((r["tenant"], r["target"], r["action"]) for r in new)
        if actual_events != expected_events or any(
            r["actor"] or r["reference"] or r["id"] <= max(event_ids, default=0)
            or not 0 < r["at"] < next(t["expires"] for t in chosen
                if (t["tenant"], t["subject"]) == (r["tenant"], r["target"]))
            for r in new
        ):
            raise ValueError("Incorrect lifecycle audit")
        changed |= {"security_devices", "security_requests", "security_events"}
    for table in before:
        if table[0] != SCHEMA or table[1] not in changed:
            if Counter(before[table]) != Counter(after[table]):
                raise ValueError("Unrelated identity state changed")
    return result
