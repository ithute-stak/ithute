"""Pure exact synthetic queue reconciliation (no database or mail access)."""
from datetime import datetime
import json


def exact_queue_delta(before, after, accepted):
    if not accepted or before.keys() != after.keys() or "scheduled_mail" not in before:
        raise ValueError("Incomplete fixture reconciliation")
    for table in before:
        if table != "scheduled_mail" and before[table] != after[table]:
            raise ValueError("An unrelated product table changed")

    def index(rows):
        result = {}
        for raw in rows:
            row = json.loads(raw)
            key = row["id"]
            if key in result:
                raise ValueError("Duplicate message identity")
            result[key] = row
        return result

    old, new = index(before["scheduled_mail"]), index(after["scheduled_mail"])
    if old.keys() != new.keys() or not set(accepted) <= old.keys():
        raise ValueError("Lost or unexpected message identity")
    for key, row in old.items():
        actual = new[key].copy()
        if key not in accepted:
            if row != actual:
                raise ValueError("Unapproved message changed")
            continue
        sent = accepted[key]
        if (row["status"] not in ("queued", "sending") or row["sent_at"] is not None
                or not row["auth_secret_encrypted"] or actual["status"] != "sent"
                or actual["auth_secret_encrypted"] is not None
                or not actual["sent_at"] or datetime.fromisoformat(actual["sent_at"]) != sent):
            raise ValueError("Approved receipt does not match")
        # Only the status, authority, sent time and write time are allowed to
        # change. Preserve every recorded message and attachment byte.
        for field in ("status", "auth_secret_encrypted", "sent_at", "updated_at"):
            actual[field] = row[field]
        if actual != row:
            raise ValueError("Accepted message content changed")
    return len(accepted)
