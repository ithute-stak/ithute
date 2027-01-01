"""Pure v1 creation receipt contract for local reviewed applications."""
from hashlib import sha256
import json

PREFIX = "access.request.reviewed.v1."


class UnknownReviewedRequest(ValueError):
    pass


class RequestHistoryConflict(ValueError):
    pass


def request_action(binding):
    # UTF-8 and sorted keys preserve exact canonical text and identity across
    # a restore without retaining a second copy of the justification.
    canonical = json.dumps(binding, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return PREFIX + sha256(canonical.encode("utf-8")).hexdigest()


def creation_receipt(binding, status, reviewer, decided, events):
    """Validate the original two creation events and optional later decision.

    Events are (id, action, actor) from one account-locked, tenant-scoped read.
    Current approval is checked for consistency but is never in the receipt.
    """
    if not events or len(events) > 3:
        raise RequestHistoryConflict("Missing or excessive application history")
    markers = [event for event in events if event[1].startswith(PREFIX)]
    if not markers:
        raise UnknownReviewedRequest("Not a v1 reviewed application")
    actor = binding["owner_user_id"]
    expected = [("access.request", actor), (request_action(binding), actor)]
    if status == "pending":
        valid_status = reviewer is None and not decided
    elif status in ("approved", "rejected"):
        valid_status = reviewer not in (None, actor) and decided
        expected.append(("access." + status, reviewer))
    else:
        valid_status = False
    if (len(markers) != 1 or not valid_status or len(events) != len(expected)
            or len({event[0] for event in events}) != len(events)
            or {(event[1], event[2]) for event in events} != set(expected)):
        raise RequestHistoryConflict("Inconsistent application history")
    return {**binding, "audit_id": markers[0][0], "version": 1}
