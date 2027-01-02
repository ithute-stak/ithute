"""Read-only monitoring contract for standalone Security deployments."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, HTTPException, Response
from ithute_shared import ProductAccess, ProductSession

from .monitoring import SEVERITY_ORDER, summarize


@dataclass(frozen=True, slots=True)
class Signal:
    tenant: str
    severity: str
    created_at: datetime
    resolved_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class Snapshot:
    tenant: str
    audit_healthy: bool
    signals: tuple[Signal, ...]


Monitor = Callable[[str, datetime], Snapshot]


def overview(snapshot: Snapshot, tenant: str, current: datetime) -> dict:
    if snapshot.tenant != tenant or type(snapshot.audit_healthy) is not bool:
        raise ValueError("Invalid scope or audit health")
    events = []
    for event in snapshot.signals:
        if event.tenant != tenant or event.severity not in SEVERITY_ORDER:
            raise ValueError("Invalid event")
        if current - timedelta(hours=24) <= event.created_at <= current:
            events.append(event)
    return summarize(events, {"healthy": snapshot.audit_healthy})


def install_monitor(app: FastAPI, access: ProductAccess, monitor: Monitor):
    @app.get("/api/v1/security/tenants/{tenant_id}/summary")
    def summary(
        response: Response,
        session: ProductSession = Depends(access.require("security.read")),
    ):
        response.headers["Cache-Control"] = "private, no-store"
        current = datetime.now(timezone.utc)
        try:
            snapshot = monitor(session.tenant, current - timedelta(hours=24))
            return overview(snapshot, session.tenant, current)
        except (ValueError, TypeError, OSError):
            raise HTTPException(
                503,
                "Security monitoring unavailable",
                headers={"Cache-Control": "no-store"},
            ) from None
