"""Exact synthetic restore delta for local project status changes."""
from datetime import datetime
import json


def exact_delta(before, after, saved):
    review = saved["review"]
    assert before.keys() == after.keys()
    projects, audit = ("hosting", "hosting_projects"), ("hosting", "hosting_audit")
    for table in before:
        if table not in (projects, audit):
            assert before[table] == after[table], table
    old = {r["id"]: r for r in map(json.loads, before[projects])}
    new = {r["id"]: r for r in map(json.loads, after[projects])}
    assert len(old) == len(before[projects]) and len(new) == len(after[projects])
    assert old.keys() == new.keys()
    key = review["project_id"]
    # The only changed project values are status and server timestamp.
    assert review["status"] in {"configured", "suspended"}
    assert saved["status"] == review["target_status"] in {"configured", "suspended"}
    assert review["status"] != saved["status"]
    assert old[key]["status"] == review["status"] and new[key]["status"] == saved["status"]
    assert old[key]["updated_at"] != new[key]["updated_at"]
    assert datetime.fromisoformat(old[key]["updated_at"]) == datetime.fromisoformat(review["updated_at"])
    assert datetime.fromisoformat(new[key]["updated_at"]) == datetime.fromisoformat(saved["updated_at"])
    for field in ("name", "slug", "runtime", "hostname", "domain_id", "storage_mb", "memory_mb", "cpu_millicores", "pid_limit"):
        assert old[key][field] == review[field]
    assert old[key]["node_id"] == review["node_id"] and old[key]["tenant_id"] == review["tenant_id"]
    old[key]["updated_at"] = new[key]["updated_at"]
    old[key]["status"] = saved["status"]
    assert old == new
    prior = {r["id"]: r for r in map(json.loads, before[audit])}
    current = {r["id"]: r for r in map(json.loads, after[audit])}
    assert len(prior) == len(before[audit]) and len(current) == len(after[audit])
    assert sum(r["tenant_id"] == review["tenant_id"] and r["resource_id"] == key
               and r["resource"] == "hosting_project" for r in prior.values()) == review["history_count"]
    assert review["request_id"] not in prior
    assert current.keys() == prior.keys() | {review["request_id"]}
    event = current.pop(review["request_id"])
    assert current == prior
    assert event["actor"] == review["actor_id"] and event["tenant_id"] == review["tenant_id"]
    assert event["resource_id"] == key and event["resource"] == "hosting_project"
    assert event["action"] == "hosting.project.status.reviewed"
    assert json.loads(event["details"]) == saved

