"""Exact, dependency-light reconciliation of disposable Operations recovery."""
from collections import Counter
import json
from uuid import UUID


def reconcile(before, after, expected):
    """Allow only each reviewed threshold change and incident acknowledgement."""
    schema = "operations"
    tables = {"accounts", "servers", "samples", "incidents", "reviews", "audit"}
    if set(before) != set(after) or set(before) != {(schema, t) for t in tables}:
        raise ValueError("Incomplete or unexpected inventory")
    if not all(before.values()) or not expected:
        raise ValueError("Unpopulated fixture")
    def records(store, table):
        rows = [json.loads(value) for value in store[schema, table]]
        indexed = {row["id"]: row for row in rows}
        if len(indexed) != len(rows):
            raise ValueError("Duplicate record")
        return indexed
    servers, incidents = records(before, "servers"), records(before, "incidents")
    original_audit = records(before, "audit")
    seen_servers, seen_incidents = set(), set()
    events = Counter()
    for item in expected:
        server, incident = item["server"], item["incident"]
        if server in seen_servers or incident in seen_incidents:
            raise ValueError("Duplicate reviewed record")
        seen_servers.add(server)
        seen_incidents.add(incident)
        row, alert = servers.get(server), incidents.get(incident)
        if not row or not alert or row["tenant_id"] != item["tenant"] or alert["server_id"] != server:
            raise ValueError("Reviewed record scope mismatch")
        if alert["status"] != "open" or alert["resolved_at"] is not None:
            raise ValueError("Unexpected previous incident")
        limits = item["limits"]
        if set(limits) != {"cpu_alert_percent", "memory_alert_percent", "disk_alert_percent", "offline_alert_minutes"}:
            raise ValueError("Incomplete limits")
        row.update(limits)
        alert["status"] = "acknowledged"
        events[(server, incident, "incident.acknowledge", item["ack_actor"])] += 1
        events[(server, server, "thresholds.update", item["threshold_actor"])] += 1
    if records(after, "servers") != servers or records(after, "incidents") != incidents:
        raise ValueError("Unexpected persisted state")
    final_audit = records(after, "audit")
    if any(final_audit.get(key) != row for key, row in original_audit.items()):
        raise ValueError("Original audit history changed")
    added = [row for key, row in final_audit.items() if key not in original_audit]
    if any(UUID(row["id"]).version != 4 for row in added):
        raise ValueError("Unexpected audit identity")
    if Counter((row["server_id"], row["reference"], row["action"], row["actor"]) for row in added) != events:
        raise ValueError("Contradictory audit changes")
    for name in tables - {"servers", "incidents", "audit"}:
        if Counter(before[schema, name]) != Counter(after[schema, name]):
            raise ValueError("Unexpected related data change")
    return len(added)
