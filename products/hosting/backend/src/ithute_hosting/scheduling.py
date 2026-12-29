from datetime import datetime, timezone

DEFAULT_NODE_OPERATION_CONCURRENCY = 2
MAX_NODE_OPERATION_CONCURRENCY = 16
AGING_INTERVAL_SECONDS = 300
MAX_AGING_BONUS = 40

_BASE_PRIORITY = {
    "retire": 10,
    "restart": 20,
    "logs": 60,
}


def operation_effective_priority(
    operation: str,
    created_at: datetime,
    *,
    now: datetime | None = None,
) -> int:
    now = now or datetime.now(timezone.utc)
    created = (
        created_at if created_at.tzinfo else created_at.replace(tzinfo=timezone.utc)
    )
    waited_seconds = max(0, int((now - created).total_seconds()))
    aging_bonus = min(MAX_AGING_BONUS, waited_seconds // AGING_INTERVAL_SECONDS)
    base = _BASE_PRIORITY.get((operation or "").strip().lower(), 50)
    return max(0, base - aging_bonus)


def _claim_sort_key(row, *, now: datetime) -> tuple:
    return (
        operation_effective_priority(row.operation, row.created_at, now=now),
        row.created_at,
        str(row.id),
    )
