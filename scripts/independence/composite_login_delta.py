"""Exact fixture-inventory and retired-session reconciliation; no database I/O."""
from collections import Counter
import json

SCHEMA = "product_login"
BASE = frozenset(("deployment", "accounts", "sessions", "flows"))
SECURITY = frozenset(("security_factors", "security_members", "security_requests",
                      "security_devices", "security_events"))
MUTABLE = frozenset(("security_factors", "security_events"))


def _rows(snapshot, table):
    return [json.loads(row) for row in snapshot[SCHEMA, table]]


def _indexed(rows, key):
    values = {row[key]: row for row in rows}
    if len(values) != len(rows):
        raise ValueError("Duplicate fixture identity")
    return values


def validate_inventory(snapshot, product, *, secured, actors, reviewers):
    """All declared auth tables, including intentionally empty transient state."""
    tables = BASE | SECURITY if secured else BASE
    if snapshot.keys() != {(SCHEMA, table) for table in tables}:
        raise ValueError("Incomplete or unexpected login inventory")
    if _rows(snapshot, "deployment") != [{"product": product}]:
        raise ValueError("Mismatched product store")
    if _rows(snapshot, "sessions") or _rows(snapshot, "flows"):
        raise ValueError("Active session or flow in recovery archive")
    accounts = _indexed(_rows(snapshot, "accounts"), "id")
    if len(accounts) != actors or len({(r["tenant"], r["subject"]) for r in accounts.values()}) != actors:
        raise ValueError("Incomplete actor inventory")
    if secured:
        if _rows(snapshot, "security_devices"):
            raise ValueError("Active device session in recovery archive")
        factors = _indexed(_rows(snapshot, "security_factors"), "account")
        memberships = _indexed(_rows(snapshot, "security_members"), "account")
        requests = _indexed(_rows(snapshot, "security_requests"), "id")
        if factors.keys() != accounts.keys():
            raise ValueError("Incomplete factor references")
        if (len(memberships) != reviewers or not memberships.keys() <= accounts.keys()
                or len(requests) != reviewers or not _rows(snapshot, "security_events")):
            raise ValueError("Incomplete reviewed policy history")
        scoped = {(r["tenant"], r["subject"]): r for r in accounts.values()}
        if len(scoped) != len(accounts):
            raise ValueError("Duplicate account scope")
        history = _rows(snapshot, "security_events")
        for request in requests.values():
            tenant, subject = request["tenant"], request["target"]
            target = scoped.get((tenant, subject))
            maker = scoped.get((tenant, request["requester"]))
            member = memberships.get(target["id"]) if target else None
            rows = sorted((r for r in history if r["reference"] == request["id"]
                           and r["action"].startswith("role.")), key=lambda r: r["id"])
            if (not target or not maker or not member or request["status"] != "approved"
                    or maker["subject"] == subject or "guard.request" not in maker["permissions"]
                    or request["role"] != member["role"] or request["permissions"] != member["permissions"]
                    or request["version"] + 1 != member["version"] or len(rows) != 2):
                raise ValueError("Incomplete reviewed role binding")
            raised, decided = rows
            approver = scoped.get((tenant, decided["actor"]))
            if (not approver or "guard.review" not in approver["permissions"]
                    or len({maker["subject"], subject, approver["subject"]}) != 3
                    or raised["action"] != "role.requested" or raised["actor"] != maker["subject"]
                    or decided["action"] != "role.approved"
                    or not (0 < raised["id"] < decided["id"]
                            and 0 < raised["at"] <= decided["at"] < request["expires"])
                    or any(r["tenant"] != tenant or r["target"] != subject for r in rows)):
                raise ValueError("Missing independent approval history")
    return accounts


def reconcile_retired(before, after, *, product, secured, actors, reviewers,
                      last_step=None, expected_events=()):
    """No account/policy drift; only expected factor counters and new audit rows."""
    accounts = validate_inventory(before, product, secured=secured, actors=actors, reviewers=reviewers)
    validate_inventory(after, product, secured=secured, actors=actors, reviewers=reviewers)
    for key, rows in before.items():
        if key[1] not in MUTABLE and Counter(rows) != Counter(after[key]):
            raise ValueError("Unexpected login state drift")
    if not secured:
        if last_step is not None or expected_events:
            raise ValueError("Unexpected security evidence without security")
        return 0
    old = _indexed(_rows(before, "security_factors"), "account")
    new = _indexed(_rows(after, "security_factors"), "account")
    if old.keys() != new.keys() or type(last_step) is not int:
        raise ValueError("Factor inventory drift")
    for k, row in old.items():
        if row["last_step"] >= last_step or new[k] != dict(row, last_step=last_step, failures=1, retry=0):
            raise ValueError("Unexpected factor counter or reference")
    prior = _indexed(_rows(before, "security_events"), "id")
    final = _indexed(_rows(after, "security_events"), "id")
    if any(final.get(key) != row for key, row in prior.items()):
        raise ValueError("Prior security history changed")
    extra = [row for key, row in final.items() if key not in prior]
    if any(row["id"] <= max(prior) for row in extra):
        raise ValueError("Security event sequence rewound")
    actual = Counter((r["tenant"], r["actor"], r["action"]) for r in extra)
    if actual != Counter(expected_events):
        raise ValueError("Unexpected security event additions")
    per_actor = {(r["tenant"], r["subject"]) for r in accounts.values()}
    if any((r["tenant"], r["actor"]) not in per_actor or r["target"] != "" for r in extra):
        raise ValueError("Wrong event owner")
    return len(extra)
