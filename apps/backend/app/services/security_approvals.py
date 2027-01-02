from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import SecurityApprovalRequest
from app.services.security_policy import SecurityApprovalError, consume


def now() -> datetime:
    return datetime.now(timezone.utc)


def consume_security_approval(
    db: Session,
    *,
    approval_id: UUID,
    action: str,
    resource_type: str,
    resource_id: str,
    payload_match: dict[str, str] | None = None,
) -> SecurityApprovalRequest:
    row = db.get(
        SecurityApprovalRequest,
        approval_id,
        with_for_update=True,
        populate_existing=True,
    )
    consume(
        row,
        now(),
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        payload_match=payload_match,
    )
    # Autoflush is off. A second locked read must see this transition.
    db.flush()
    return row
