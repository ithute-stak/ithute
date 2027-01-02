"""Independent expected receipt construction and multi-claim exact comparison."""
from collections import Counter
from hashlib import sha256
import json
from uuid import UUID, uuid5

TICKETS = ("customer_operations", "support_tickets")
AUDIT = ("customer_operations", "audit")


def stage_event(intent):
    """Versioned local disabled-client audit binding, independent of stored data."""
    keys = ("request_id", "tenant_id", "owner_user_id", "requested_product",
            "client_id", "name", "scopes")
    binding = {**{key: intent[key] for key in keys}, "active": False,
               "credential_issued": False}
    encoded = json.dumps(binding, sort_keys=True, separators=(",", ":")).encode()
    return f"client.stage.{binding['request_id']}.{sha256(encoded).hexdigest()}"


def claim_receipt(review):
    canonical = json.dumps(review, sort_keys=True, separators=(",", ":"))
    event = uuid5(UUID(review["ticket_id"]), "customer_operations.ticket_claim.v1:" + canonical)
    return {**review, "audit_id": str(event), "assigned": True}


def indexed(rows):
    result = {json.loads(row)["id"]: row for row in rows}
    if len(result) != len(rows):
        raise AssertionError("Duplicate source or final record identity")
    return result


def reconcile_claims(before, after, receipts):
    """Check every independent receipt, complete history and final table multiset."""
    from .customer_claim_delta import exact_delta

    if before.keys() != after.keys() or not {TICKETS, AUDIT} <= before.keys():
        raise AssertionError("Unexpected product table layout")
    ids = [row["ticket_id"] for row in receipts]
    events = [row["audit_id"] for row in receipts]
    if not ids or len(set(ids)) != len(ids) or len(set(events)) != len(events):
        raise AssertionError("Missing or duplicate claimed tickets or events")
    final_tickets, final_audit = indexed(after[TICKETS]), indexed(after[AUDIT])
    current = {table: list(rows) for table, rows in before.items()}
    for receipt in receipts:
        review = {key: value for key, value in receipt.items() if key not in ("audit_id", "assigned")}
        if receipt != claim_receipt(review):
            raise AssertionError("Claimed event not bound to exact reviewed data")
        t, a = indexed(current[TICKETS]), indexed(current[AUDIT])
        key, event = receipt["ticket_id"], receipt["audit_id"]
        if key not in t or key not in final_tickets or event in a or event not in final_audit:
            raise AssertionError("Missing updated ticket or appended audit")
        t[key], a[event] = final_tickets[key], final_audit[event]
        future = current | {TICKETS: sorted(t.values()), AUDIT: sorted(a.values())}
        exact_delta(current, future, receipt)
        current = future
    for table, rows in after.items():
        if Counter(rows) != Counter(current[table]):
            raise AssertionError(f"Unreconciled product table: {table}")
    return len(receipts)
