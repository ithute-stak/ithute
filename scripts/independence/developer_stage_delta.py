"""Compare all restored Developer product tables for exact append-only staging."""
from collections import Counter
import json


def stage_delta(before, after, expected):
    """Check every old row plus the exact new client and audit per receipt."""
    client_table, audit_table = ("developer", "clients"), ("developer", "audit")
    if before.keys() != after.keys() or not {client_table, audit_table} <= before.keys():
        raise ValueError("Unexpected table coverage")
    expected_ids = {receipt["id"] for receipt, _, _ in expected}
    if not expected_ids or len(expected_ids) != len(expected):
        raise ValueError("Expected distinct staged client IDs")
    added = {}
    for table in before:
        old, new = Counter(before[table]), Counter(after[table])
        if old - new:
            raise ValueError("Existing history changed")
        difference = list((new - old).elements())
        if len(difference) != (len(expected) if table in (client_table, audit_table) else 0):
            raise ValueError("Unexpected staged table delta")
        added[table] = [json.loads(row) for row in difference]
    clients = {row["id"]: row for row in added[client_table]}
    audits = {row["resource_id"]: row for row in added[audit_table]}
    if set(clients) != expected_ids or set(audits) != expected_ids:
        raise ValueError("Unexpected staged identity")
    for receipt, actor, action in expected:
        row, audit = clients[receipt["id"]], audits[receipt["id"]]
        fields = {k: receipt[k] for k in ("id", "tenant_id", "owner_user_id", "client_id", "name", "scopes", "active")}
        fields["product"] = receipt["requested_product"]
        if any(row.get(k) != v for k, v in fields.items()) or row.get("active") is not False:
            raise ValueError("Contradictory staged client")
        evidence = {"tenant_id": receipt["tenant_id"], "actor_user_id": actor,
                    "resource_type": "clients", "resource_id": receipt["id"], "action": action}
        if any(audit.get(k) != v for k, v in evidence.items()):
            raise ValueError("Contradictory staging audit")
    return len(expected)
