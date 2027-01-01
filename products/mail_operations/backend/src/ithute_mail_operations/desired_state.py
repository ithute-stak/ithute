"""Versioned local mailbox lifecycle receipt, using the existing audit ledger."""
import re
from uuid import UUID, uuid5

MAX_REVISION = 2_147_483_646
_ACTION = re.compile(r"mailbox\.desired-state\.v1\.(active|suspended)\.([1-9][0-9]{0,9})")


def audit_id(mailbox_id: UUID, request_id: UUID) -> UUID:
    if request_id.version != 4:
        raise ValueError("Invalid request identity")
    return uuid5(mailbox_id, "mailbox-desired-state-v1:" + request_id.hex)


def audit_action(status: str, revision: int) -> str:
    if status not in ("active", "suspended") or type(revision) != int or not 1 <= revision <= MAX_REVISION:
        raise ValueError("Invalid desired state")
    return f"mailbox.desired-state.v1.{status}.{revision}"


def receipt(action: str, *, mailbox_id: UUID, tenant_id: UUID, request_id: UUID) -> dict:
    match = _ACTION.fullmatch(action)
    if not match:
        raise ValueError("Unknown mailbox receipt")
    status, prior = match[1], int(match[2])
    if audit_action(status, prior) != action:
        raise ValueError("Invalid receipt")
    return dict(
        mailbox_id=mailbox_id, tenant_id=tenant_id, request_id=request_id,
        expected_revision=prior, revision=prior + 1, status=status,
        sync="pending", dispatched=False,
    )
