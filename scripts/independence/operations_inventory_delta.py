"""Reconcile every restored table after one reviewed inventory registration."""
from collections import Counter
from datetime import datetime
import json


def exact_delta(before, after, receipt, actor):
    if set(before) != set(after):
        raise AssertionError("Restored table set changed")
    expected_tables = {("operations", "servers"), ("operations", "audit")}
    changed = {key for key in before if Counter(before[key]) != Counter(after[key])}
    if changed != expected_tables:
        raise AssertionError("Unexpected changed tables")
    added = {}
    for key in expected_tables:
        prior, later = Counter(before[key]), Counter(after[key])
        if prior - later:
            raise AssertionError("Existing rows changed or disappeared")
        delta = list((later - prior).elements())
        if len(delta) != 1:
            raise AssertionError("Expected one inserted row per table")
        added[key[1]] = json.loads(delta[0])
    row = added["servers"]
    expected = {
        "id": receipt["server_id"], "tenant_id": receipt["tenant_id"],
        "name": receipt["name"], "hostname": receipt["hostname"],
        "region": receipt["region"], "roles_json": json.dumps([receipt["role"]], separators=(",", ":")),
        "status": "disabled", "public_ip": None, "provider": None, "notes": None,
        "cpu_alert_percent": 90, "memory_alert_percent": 90, "disk_alert_percent": 85,
        "offline_alert_minutes": 5,
    }
    if row != expected or row["id"] != receipt["request_id"] or receipt["status"] != "disabled":
        raise AssertionError("Stored inventory differs from the exact review")
    audit = added["audit"]
    if set(audit) != {"id", "actor", "action", "server_id", "reference", "created_at"}:
        raise AssertionError("Unexpected audit structure")
    stamp = datetime.fromisoformat(audit["created_at"])
    if stamp.tzinfo is None:
        raise AssertionError("Missing audit timestamp offset")
    if {key: value for key, value in audit.items() if key != "created_at"} != {
        "id": receipt["audit_id"], "actor": str(actor), "action": "server.register.reviewed",
        "server_id": receipt["request_id"], "reference": receipt["request_id"],
    }:
        raise AssertionError("Incorrect registration audit")
