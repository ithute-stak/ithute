"""Exact synthetic threshold-change reconciliation; not a scoring policy."""
from collections import Counter
import json
from uuid import UUID

from .reviewed_workload import additions, unchanged_except

SCHEMA = "operations"
TABLES = {"accounts", "servers", "samples", "incidents", "reviews", "audit"}
LIMITS = {"cpu_alert_percent", "memory_alert_percent", "disk_alert_percent",
          "offline_alert_minutes"}


def reconcile(before, after, reviewed):
    """Accept precisely the supplied reviewed server scopes, limits and audits."""
    if set(before) != {(SCHEMA, table) for table in TABLES} or not all(before.values()):
        raise ValueError("Incomplete synthetic Operations history")
    unchanged_except(before, after, {(SCHEMA, "servers"), (SCHEMA, "audit")})

    def index(store, table):
        rows = [json.loads(row) for row in store[SCHEMA, table]]
        values = {row["id"]: row for row in rows}
        if len(values) != len(rows):
            raise ValueError("Duplicate synthetic record")
        return values

    old, current = index(before, "servers"), index(after, "servers")
    prior_audit, final_audit = index(before, "audit"), index(after, "audit")
    if any(final_audit.get(key) != row for key, row in prior_audit.items()):
        raise ValueError("Existing audit changed")
    expected = Counter()
    seen = set()
    for item in reviewed:
        key = item["server_id"]
        row = old.get(key)
        if key in seen or row is None or row["tenant_id"] != item["tenant_id"]:
            raise ValueError("Duplicate or foreign reviewed server")
        if set(item["previous"]) != LIMITS or set(item["limits"]) != LIMITS:
            raise ValueError("Incomplete reviewed limits")
        if any(row[k] != v for k, v in item["previous"].items()):
            raise ValueError("Previous reviewed limits mismatch")
        if item["previous"] == item["limits"]:
            raise ValueError("No reviewed change")
        seen.add(key)
        row.update(item["limits"])
        expected[(key, key, "thresholds.update", item["actor"])] += 1
    if not seen or current != old:
        raise ValueError("Unexpected server change")
    records = additions(before, after, (SCHEMA, "audit"), len(seen))
    if any(UUID(r["id"]).version != 4 or not r["created_at"] for r in records):
        raise ValueError("Invalid new audit identity")
    actual = Counter((r["server_id"], r["reference"], r["action"], r["actor"]) for r in records)
    if actual != expected:
        raise ValueError("Unexpected reviewed audit")
    return len(records)
