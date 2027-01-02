from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, IthuteSecurityEvent
from app.services.audit_integrity import verify_audit_row
from app.services.security_policy import (
    SEVERITY_ORDER,
    audit_health,
    serialize_security_event,
    summarize,
)


def audit_integrity_status(db: Session, limit: int = 1000) -> dict:
    rows = list(
        db.scalars(
            select(AuditLog)
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(max(1, min(limit, 5000)))
        )
    )
    rows.reverse()

    return audit_health(rows, verify_audit_row)


def security_operations_summary(db: Session) -> dict:
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    events = list(
        db.scalars(
            select(IthuteSecurityEvent)
            .where(IthuteSecurityEvent.created_at >= since)
            .order_by(IthuteSecurityEvent.created_at.desc())
            .limit(2000)
        )
    )
    return summarize(events, audit_integrity_status(db))
