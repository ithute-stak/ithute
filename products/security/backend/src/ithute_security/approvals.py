"""State transitions run inside the caller's transaction and row lock."""

import json
from datetime import datetime, timedelta
from uuid import UUID


class SecurityApprovalError(RuntimeError):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


def request_values(payload, actor: UUID, current: datetime, ttl_minutes: int) -> dict:
    return dict(
        action=payload.action,
        resource_type=payload.resource_type,
        resource_id=payload.resource_id,
        payload_json=json.dumps(payload.payload, sort_keys=True, separators=(",", ":")),
        requested_by_user_id=actor,
        expires_at=current + timedelta(minutes=ttl_minutes),
    )


def decision(row, actor: UUID, current: datetime, *, approve: bool):
    if row is None:
        raise SecurityApprovalError("security approval not found", 404)
    if row.status != "pending":
        raise SecurityApprovalError("security approval is no longer pending")
    if approve:
        if row.expires_at <= current:
            row.status = "expired"
            raise SecurityApprovalError("security approval expired")
        if row.requested_by_user_id == actor:
            raise SecurityApprovalError(
                "requester cannot approve their own security change"
            )
    row.status = "approved" if approve else "rejected"
    row.approved_by_user_id = actor
    row.approved_at = current
    return row


def approval_log(row, actor: UUID, operation: str) -> dict:
    if operation not in {"request", "approve", "reject"}:
        raise ValueError("Invalid approval operation")
    return dict(
        actor_user_id=actor,
        action="security.approval." + operation,
        resource_type=row.resource_type,
        resource_id=row.resource_id,
        metadata_json=json.dumps(
            {"approval_id": str(row.id), "action": row.action}, sort_keys=True
        ),
    )


def consume(
    row,
    current: datetime,
    *,
    action: str,
    resource_type: str,
    resource_id: str,
    payload_match: dict[str, str] | None = None,
):
    if row is None:
        raise SecurityApprovalError("security approval not found")
    if row.status != "approved" or row.approved_at is None:
        raise SecurityApprovalError("security approval is not approved")
    if row.expires_at <= current:
        row.status = "expired"
        raise SecurityApprovalError("security approval expired")
    if row.consumed_at is not None:
        raise SecurityApprovalError("security approval was already consumed")
    if (
        row.action != action
        or row.resource_type != resource_type
        or row.resource_id != resource_id
    ):
        raise SecurityApprovalError("security approval does not match this operation")
    if payload_match:
        try:
            approved_payload = json.loads(row.payload_json or "{}")
        except json.JSONDecodeError as exc:
            raise SecurityApprovalError("security approval payload is invalid") from exc
        if not isinstance(approved_payload, dict):
            raise SecurityApprovalError("security approval payload is invalid")
        for key, value in payload_match.items():
            if str(approved_payload.get(key) or "") != str(value):
                raise SecurityApprovalError(
                    "security approval payload does not match this operation"
                )
    row.consumed_at = current
    row.status = "consumed"
    return row
