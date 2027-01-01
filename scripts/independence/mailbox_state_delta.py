"""Reconcile one exact local mailbox desired-state update, without exporting rows."""
import json
from collections import Counter
from datetime import datetime
from uuid import UUID, uuid5

MAILBOXES = ("mail_operations", "mailboxes")
PENDING = ("mail_operations", "pending_sync")
AUDIT = ("mail_operations", "audit")


def _rows(snapshot, table, key):
    rows = [json.loads(row) for row in snapshot[table]]
    result = {row[key]: row for row in rows}
    if len(result) != len(rows):
        raise ValueError("Duplicate restored mailbox identity")
    return result


def reconcile(before, after, *, mailbox_id, tenant_id, actor_id, action, changes, request_id=None):
    """All service rows except expected metadata, revision and one audit are immutable.

    Inputs are in-memory synthetic snapshots. Never include row values in errors.
    Login and optional Security tables may be compared separately by their owner.
    """
    before = {k: v for k, v in before.items() if k[0] == "mail_operations"}
    after = {k: v for k, v in after.items() if k[0] == "mail_operations"}
    if before.keys() != after.keys() or not {MAILBOXES, PENDING, AUDIT} <= before.keys():
        raise ValueError("Incomplete mailbox store")
    if request_id is None and action not in {"mailbox.update", "mailbox.suspend", "mailbox.restore"}:
        raise ValueError("Unsupported local mailbox update")
    permitted = {"display_name", "quota_bytes"} if action == "mailbox.update" else {"status"}
    if not changes or not set(changes) <= permitted:
        raise ValueError("Unexpected mailbox change")
    prior, current = _rows(before, MAILBOXES, "id"), _rows(after, MAILBOXES, "id")
    if prior.keys() != current.keys() or mailbox_id not in prior:
        raise ValueError("Mailbox identities changed")
    expected = dict(prior[mailbox_id], **changes)
    if expected["tenant_id"] != tenant_id:
        raise ValueError("Mailbox scope changed")
    try:
        earlier = datetime.fromisoformat(expected["updated_at"])
        later = datetime.fromisoformat(current[mailbox_id]["updated_at"])
        if earlier.utcoffset() is None or later.utcoffset() is None or later < earlier:
            raise ValueError()
    except (KeyError, ValueError, TypeError):
        raise ValueError("Mailbox update instant invalid") from None
    expected["updated_at"] = current[mailbox_id]["updated_at"]
    previous_status = prior[mailbox_id]["status"]
    prior[mailbox_id] = expected
    if prior != current:
        raise ValueError("Unexpected mailbox metadata change")
    pending, got = _rows(before, PENDING, "mailbox_id"), _rows(after, PENDING, "mailbox_id")
    if mailbox_id not in pending or pending.keys() != got.keys():
        raise ValueError("Missing or new desired-state identity")
    revision = pending[mailbox_id]["revision"]
    if type(revision) is not int or revision < 1 or pending[mailbox_id]["status"] != previous_status:
        raise ValueError("Invalid prior desired-state revision")
    if request_id is not None:
        target = changes.get("status")
        if (set(changes) != {"status"} or target not in {"active", "suspended"}
                or target == previous_status or action != f"mailbox.desired-state.v1.{target}.{revision}"):
            raise ValueError("Invalid reviewed transition")
        try:
            reference = UUID(request_id)
            if reference.version != 4:
                raise ValueError()
            expected_audit = str(uuid5(UUID(mailbox_id), "mailbox-desired-state-v1:" + reference.hex))
        except (ValueError, TypeError, AttributeError):
            raise ValueError("Invalid reviewed request identity") from None
    pending[mailbox_id] = dict(pending[mailbox_id], revision=revision+1,
                               status=expected["status"])
    if pending != got:
        raise ValueError("Pending sync revision or state changed unexpectedly")
    old, new = Counter(before[AUDIT]), Counter(after[AUDIT])
    if old-new or sum((new-old).values()) != 1:
        raise ValueError("Expected exactly one new mailbox audit")
    event = json.loads(next(iter((new-old).elements())))
    if (event.get("tenant_id"), event.get("actor"), event.get("action"), event.get("resource")) != (
        tenant_id, actor_id, action, mailbox_id) or not event.get("id") or not event.get("created_at"):
        raise ValueError("Unrelated mailbox audit")
    if request_id is not None and event["id"] != expected_audit:
        raise ValueError("Unexpected reviewed audit identity")
    if event["id"] in _rows(before, AUDIT, "id"):
        raise ValueError("Reused mailbox audit identity")
    for table in before.keys() - {MAILBOXES, PENDING, AUDIT}:
        if Counter(before[table]) != Counter(after[table]):
            raise ValueError("Unrelated Mail Operations state changed")
    return pending[mailbox_id]["revision"]
