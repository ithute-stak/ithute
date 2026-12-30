"""Offline, insert-only recovery of local review decisions. No transport adapter.

The operator must authenticate both the frozen newer database and the independent
allowlist. Reconciliation never proves dispatch or authorizes a queue operation.
"""

from dataclasses import dataclass
from datetime import datetime
import re
from uuid import UUID

from sqlalchemy import select, text

from .storage import Account, Audit, QueueReview


@dataclass(frozen=True)
class DecisionV1:
    tenant: UUID
    snapshot: UUID
    queue_id: str
    action: str
    requester: UUID
    requested_at: datetime
    request_audit: UUID
    reviewer: UUID
    decision: str
    decided_at: datetime
    decision_audit: UUID

    def validate(self, tenant):
        ids = (
            self.tenant, self.snapshot, self.requester, self.request_audit,
            self.reviewer, self.decision_audit,
        )
        if (
            not all(isinstance(value, UUID) and value.int for value in ids)
            or self.tenant != tenant
            or self.requester == self.reviewer
            or self.request_audit == self.decision_audit
            or self.action not in ("retry", "delete")
            or self.decision not in ("approved", "rejected")
            or not isinstance(self.queue_id, str)
            or not re.fullmatch(r"[A-F0-9]{5,32}", self.queue_id)
            or not all(
                isinstance(t, datetime) and t.utcoffset() is not None
                for t in (self.requested_at, self.decided_at)
            )
            or self.decided_at < self.requested_at
        ):
            raise ValueError("Invalid review evidence")

    def event(self):
        return dict(
            id=self.decision_audit,
            tenant_id=self.tenant,
            resource=f"{self.snapshot}/{self.queue_id}/{self.action}",
            actor=self.reviewer,
            action="queue." + self.decision,
            created_at=self.decided_at,
        )


def _check(db, item):
    # The original request event identifies a tenant, queue ID and instant,
    # but no snapshot. Require a unique match in both directions.
    reviews = db.execute(
        select(QueueReview.snapshot_id, QueueReview.actor, QueueReview.action).where(
            QueueReview.tenant_id == item.tenant,
            QueueReview.queue_id == item.queue_id,
            QueueReview.created_at == item.requested_at,
        ).limit(2)
    ).all()
    if reviews != [(item.snapshot, item.requester, item.action)]:
        raise ValueError("Missing or ambiguous request")

    # Legacy request audit keys omit the snapshot. Reject ambiguous evidence.
    requests = db.execute(
        select(Audit.id, Audit.action, Audit.actor).where(
            Audit.tenant_id == item.tenant,
            Audit.resource == item.queue_id,
            Audit.created_at == item.requested_at,
            Audit.action.startswith("queue.review."),
        ).limit(2)
    ).all()
    if requests != [(item.request_audit, "queue.review." + item.action, item.requester)]:
        raise ValueError("Request audit mismatch")

    events = db.execute(
        select(Audit.__table__).where(
            Audit.tenant_id == item.tenant,
            Audit.resource.startswith(f"{item.snapshot}/{item.queue_id}/"),
        ).limit(2)
    ).mappings().all()
    if events and events != [item.event()]:
        raise ValueError("Conflicting review history")
    return bool(events)


def reconcile(source, target, tenant: UUID, approved: tuple[DecisionV1, ...]) -> int:
    """Use a frozen source Engine and a caller-owned target Connection transaction.

    Returns the number of new decision audits. The caller controls final commit.
    Stop writers and keep delivery disabled throughout the offline rehearsal.
    """
    if (
        source.dialect.name != "postgresql"
        or target.dialect.name != "postgresql"
        or not target.in_transaction()
        or not isinstance(tenant, UUID)
        or not isinstance(approved, tuple)
        or not approved
    ):
        raise ValueError("Explicit tenant, evidence and PostgreSQL transaction required")
    keys, audits = set(), set()
    for item in approved:
        if type(item) is not DecisionV1:
            raise ValueError("Expected decision v1")
        item.validate(tenant)
        keys.add((item.snapshot, item.queue_id))
        audits.update((item.request_audit, item.decision_audit))
    if len(keys) != len(approved) or len(audits) != 2 * len(approved):
        raise ValueError("Repeated review or audit identity")

    account = select(Account.tenant_id).where(Account.tenant_id == tenant)
    with source.connect() as db, db.begin():
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        if db.scalar(account) != tenant or not all(_check(db, row) for row in approved):
            raise ValueError("Missing source decision")

    with target.begin_nested():
        if target.scalar(account.with_for_update()) != tenant:
            raise ValueError("Missing destination account")
        missing = [row.event() for row in approved if not _check(target, row)]
        if missing:
            target.execute(Audit.__table__.insert(), missing)
        if not all(_check(target, row) for row in approved):
            raise ValueError("Incomplete decision reconciliation")
        return len(missing)
