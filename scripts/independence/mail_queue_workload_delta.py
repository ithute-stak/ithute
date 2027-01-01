"""Complete synthetic review history comparison; no transport or database access."""
import json
from datetime import datetime
from uuid import UUID

from .mail_queue_review_delta import AUDIT, REVIEW, review_delta
from .reviewed_workload import additions


def compare(before, after, expected):
    """Expected decisions map (tenant, snapshot, queue_id) to actor and state.

    Verify every original row, each specific added audit, the independent
    requester, exact action, and chronological order. No request is added.
    """
    if not expected:
        raise ValueError("Explicit expected decisions required")
    review_delta(before, after, requests=0, decisions=len(expected))
    existing = {}
    for raw in before[REVIEW]:
        row = json.loads(raw)
        key = (row["tenant_id"], row["snapshot_id"], row["queue_id"])
        if key in existing:
            raise ValueError("Duplicate review identity")
        existing[key] = row
    old_ids = {json.loads(raw)["id"] for raw in before[AUDIT]}
    if len(old_ids) != len(before[AUDIT]):
        raise ValueError("Duplicate prior audit identity")
    added = {}
    for event in additions(before, after, AUDIT, len(expected)):
        try:
            snap, queue, action = event["resource"].split("/")
            key = (event["tenant_id"], snap, queue)
            row = existing[key]
            reviewer, state = expected[key]
            when = datetime.fromisoformat(event["created_at"])
            requested = datetime.fromisoformat(row["created_at"])
            audit_id = UUID(event["id"])
            if (audit_id.version != 4 or event["id"] in old_ids or key in added
                    or action != row["action"] or reviewer == row["actor"]
                    or event["actor"] != reviewer or state not in ("approved", "rejected")
                    or event["action"] != "queue." + state
                    or when.utcoffset() is None or requested.utcoffset() is None
                    or when < requested):
                raise ValueError("Incorrect decision, authority or chronology")
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ValueError("Incorrect reviewed queue decision") from exc
        old_ids.add(event["id"])
        added[key] = event["id"]
    if added.keys() != expected.keys():
        raise ValueError("Incomplete expected decisions")
    return added
