"""Exact row reconciliation for a disposable Identity lifecycle transition."""
from collections import Counter
import json

SCHEMA = "product_login"
BASE = {"deployment", "accounts", "sessions", "flows", "account_tickets"}
SECURED = {"security_events", "security_factors", "security_members", "security_requests", "security_devices"}


def rows(snapshot, table):
    return [json.loads(value) for value in snapshot[(SCHEMA, table)]]


def _same(actual, expected, message):
    canonical = lambda values: Counter(json.dumps(v, sort_keys=True, allow_nan=False) for v in values)
    if canonical(actual) != canonical(expected):
        raise ValueError(message)


def validate_redemption(before, after, digest, purpose, secured):
    """Only the selected ticket, its account, dependent sessions and audit may change.

    No credentials or raw row contents are included in error messages. Inputs
    are snapshots from the isolated synthetic fixture, not production exports.
    """
    required = BASE | (SECURED if secured else set())
    if before.keys() != after.keys() or not {(SCHEMA, name) for name in required} <= before.keys():
        raise ValueError("Incomplete lifecycle snapshot")
    matching = [row for row in rows(before, "account_tickets") if row["digest"] == digest]
    if len(matching) != 1 or matching[0]["purpose"] != purpose:
        raise ValueError("Incorrect lifecycle ticket")
    ticket = matching[0]
    _same(rows(after, "account_tickets"), [r for r in rows(before, "account_tickets") if r["digest"] != digest], "Ticket set changed unexpectedly")
    previous = rows(before, "accounts")
    current = rows(after, "accounts")
    untouched = [r for r in previous if r["id"] != ticket["account"]]
    touched = [r for r in current if (r["tenant"], r["subject"]) == (ticket["tenant"], ticket["subject"])]
    if len(touched) != 1:
        raise ValueError("Incorrect redeemed account")
    selected = touched[0]
    if purpose == "register":
        if ticket["account"] is not None or len(untouched) != len(previous) or selected["id"] in {r["id"] for r in previous}:
            raise ValueError("Invitation did not preserve account identity")
        expected = {"tenant": ticket["tenant"], "subject": ticket["subject"], "username": ticket["name"],
                    "permissions": [], "active": True, "issuer": None, "external_id": None, "failures": 0, "retry": 0}
        if any(selected[k] != value for k, value in expected.items()):
            raise ValueError("Unexpected registration grant or identity")
    elif purpose == "recover":
        prior = [r for r in previous if r["id"] == ticket["account"]]
        if len(prior) != 1 or selected["id"] != ticket["account"]:
            raise ValueError("Recovery replaced the account identity")
        old = prior[0]
        if any(selected[k] != v for k, v in old.items() if k not in {"salt", "digest", "retry", "failures"}):
            raise ValueError("Recovery changed account ownership or permissions")
        if (selected["salt"] == old["salt"] or selected["digest"] == old["digest"] or selected["retry"] or selected["failures"]):
            raise ValueError("Recovery did not replace password state")
    else:
        raise ValueError("Unsupported lifecycle purpose")
    if not all(isinstance(selected[k], str) and selected[k] for k in ("salt", "digest")):
        raise ValueError("Missing local password state")
    _same(current, untouched + [selected], "Unselected account changed")
    account = ticket["account"]
    expected_sessions = [r for r in rows(before, "sessions") if account is None or r["account"] != account]
    _same(rows(after, "sessions"), expected_sessions, "Incorrect session invalidation")
    changed = {"account_tickets", "accounts", "sessions"}
    if secured:
        expected_devices = [r for r in rows(before, "security_devices") if account is None or r["account"] != account]
        _same(rows(after, "security_devices"), expected_devices, "Incorrect device invalidation")
        requests = rows(before, "security_requests")
        for r in requests:
            if (purpose == "recover" and r["tenant"] == ticket["tenant"] and r["status"] == "pending"
                    and ticket["subject"] in (r["requester"], r["target"])):
                r["status"] = "cancelled"
        _same(rows(after, "security_requests"), requests, "Incorrect pending request cancellation")
        old_events, current_events = rows(before, "security_events"), rows(after, "security_events")
        ids = {r["id"] for r in old_events}
        _same([r for r in current_events if r["id"] in ids], old_events, "Existing audit history changed")
        new_events = [r for r in current_events if r["id"] not in ids]
        if len(new_events) != 1 or any(new_events[0][k] != v for k, v in {
            "tenant": ticket["tenant"], "action": purpose + ".completed", "target": ticket["subject"], "actor": "", "reference": ""
        }.items()):
            raise ValueError("Wrong lifecycle completion audit")
        changed |= {"security_devices", "security_requests", "security_events"}
    for key in before:
        if key[0] != SCHEMA or key[1] not in changed:
            if Counter(before[key]) != Counter(after[key]):
                raise ValueError("Unrelated table changed")
    return selected["id"]
