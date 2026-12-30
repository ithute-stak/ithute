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


@dataclass(frozen=True, repr=False)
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


def _verify_history(db, *, writing):
    # The account lock alone cannot establish complete visibility of requests
    # or exclude concurrent direct audit inserts. Hold all three relations.
    mode = "SHARE ROW EXCLUSIVE" if writing else "ACCESS SHARE"
    timeout = db.scalar(text("SHOW lock_timeout"))
    db.execute(text("SET LOCAL lock_timeout='5s'"))
    db.execute(
        text(
            "LOCK TABLE ONLY mail_operations.accounts, ONLY mail_operations.audit, "
            f"ONLY mail_operations.queue_reviews IN {mode} MODE"
        )
    )
    db.execute(
        text("SELECT set_config('lock_timeout',:original,true)"), {"original": timeout}
    )
    keys = db.execute(text("""
        SELECT c.relname,
               ARRAY(SELECT a.attname::text FROM unnest(i.indkey) WITH ORDINALITY k(num,pos)
                     JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid AND a.attnum=k.num
                     WHERE k.pos<=i.indnkeyatts ORDER BY k.pos)
        FROM pg_catalog.pg_class c JOIN pg_catalog.pg_index i ON i.indrelid=c.oid
        WHERE c.relnamespace='mail_operations'::regnamespace
          AND c.relname IN ('accounts','audit','queue_reviews')
          AND c.relkind='r' AND NOT c.relispartition AND NOT c.relrowsecurity
          AND NOT c.relhasrules AND i.indisprimary AND i.indisvalid
          AND i.indisready AND i.indimmediate
          AND NOT EXISTS (SELECT FROM pg_catalog.pg_inherits WHERE inhparent=c.oid OR inhrelid=c.oid)
          AND NOT EXISTS (SELECT FROM pg_catalog.pg_trigger WHERE tgrelid=c.oid AND NOT tgisinternal)
    """)).all()
    if dict(keys) != {
        "accounts": ["tenant_id"],
        "audit": ["id"],
        "queue_reviews": ["tenant_id", "snapshot_id", "queue_id"],
    }:
        raise ValueError("Filtered or ambiguous review history")
    links = db.execute(text("""
        SELECT c.relname, a.attname, b.attname
        FROM pg_catalog.pg_constraint f
        JOIN pg_catalog.pg_class c ON c.oid=f.conrelid
        JOIN pg_catalog.pg_attribute a ON a.attrelid=f.conrelid AND a.attnum=f.conkey[1]
        JOIN pg_catalog.pg_attribute b ON b.attrelid=f.confrelid AND b.attnum=f.confkey[1]
        WHERE f.contype='f' AND f.convalidated AND NOT f.condeferrable
          AND cardinality(f.conkey)=1 AND f.confdeltype='a' AND f.confupdtype='a'
          AND f.confrelid='mail_operations.accounts'::regclass
          AND f.conrelid IN ('mail_operations.audit'::regclass,'mail_operations.queue_reviews'::regclass)
        ORDER BY c.relname
    """)).all()
    if links != [
        (table, "tenant_id", "tenant_id") for table in ("audit", "queue_reviews")
    ]:
        raise ValueError("Missing review account binding")


def reconcile(source, target, tenant: UUID, approved: tuple[DecisionV1, ...]) -> int:
    """Use a frozen source Engine and a caller-owned target Connection transaction.

    Returns the number of new decision audits. The caller controls final commit.
    Stop writers and keep delivery disabled throughout the offline rehearsal.
    """
    if (
        source.dialect.name != "postgresql"
        or target.dialect.name != "postgresql"
        or not target.in_transaction()
        or getattr(target.connection.driver_connection, "autocommit", None) is not False
        or not isinstance(tenant, UUID)
        or not isinstance(approved, tuple)
        or not approved
    ):
        raise ValueError(
            "Explicit tenant, evidence and PostgreSQL transaction required"
        )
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
        if (
            not db.scalar(text("""
            SELECT current_setting('transaction_read_only')='on'
               AND current_setting('transaction_isolation')='repeatable read'
        """))
            or db.scalar(text("SELECT current_database()"))
            == target.scalar(text("SELECT current_database()"))
        ):
            raise ValueError("Separate frozen review source required")
        _verify_history(db, writing=False)
        if db.scalar(account) != tenant or not all(_check(db, row) for row in approved):
            raise ValueError("Missing source decision")

    with target.begin_nested():
        _verify_history(target, writing=True)
        if target.scalar(account.with_for_update()) != tenant:
            raise ValueError("Missing destination account")
        missing = [row.event() for row in approved if not _check(target, row)]
        if missing:
            target.execute(Audit.__table__.insert(), missing)
        if not all(_check(target, row) for row in approved):
            raise ValueError("Incomplete decision reconciliation")
        return len(missing)
