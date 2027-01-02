"""Whole-store synthetic support claim reconciliation (no external dependencies)."""
import json


def exact_delta(before, after, receipt):
    """Require one exact claim event, only assigned actor/time changed on one ticket."""
    assert receipt["assigned"] is True
    assert before.keys() == after.keys()
    scope = "customer_operations"
    tickets, audit = (scope, "support_tickets"), (scope, "audit")
    for key in before:
        if key not in (tickets, audit):
            assert before[key] == after[key], key
    def rows(snapshot, key):
        records = [json.loads(row) for row in snapshot[key]]
        result = {row["id"]: row for row in records}
        assert len(result) == len(records)
        return result
    prior, current = rows(before, tickets), rows(after, tickets)
    key = receipt["ticket_id"]
    assert prior.keys() == current.keys() and key in prior
    ticket = prior[key]
    assert ticket["assigned_to_user_id"] is None
    assert ticket["tenant_id"] == receipt["tenant_id"]
    assert ticket["ticket_number"] == receipt["ticket_number"]
    assert ticket["priority"] == receipt["priority"]
    assert ticket["status"] == "open" and ticket["closed_at"] is None
    assert sum(
        json.loads(row)["ticket_id"] == key
        for row in before[(scope, "support_ticket_messages")]
    ) == receipt["messages"]
    expected = prior[key] | {"assigned_to_user_id": receipt["staff_id"],
                             "updated_at": current[key]["updated_at"]}
    assert current[key] == expected
    for other in prior.keys() - {key}:
        assert current[other] == prior[other]
    prior, current = rows(before, audit), rows(after, audit)
    assert sum(
        row["tenant_id"] == receipt["tenant_id"]
        and row["resource_type"] == "support_ticket"
        and row["resource_id"] == key
        for row in prior.values()
    ) == receipt["revision"]
    event = receipt["audit_id"]
    assert current.keys() == prior.keys() | {event} and event not in prior
    assert all(current[k] == v for k, v in prior.items())
    record = current[event]
    assert record["created_at"]
    assert record == {
        "id": event, "tenant_id": receipt["tenant_id"],
        "actor_user_id": receipt["staff_id"], "action": "support.ticket.claim",
        "resource_type": "support_ticket", "resource_id": key,
        "created_at": record["created_at"],
    }

