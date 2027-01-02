"""Offline, insert-only recovery of local review decisions. No transport adapter.

The operator must authenticate both the frozen newer database and the independent
allowlist. Reconciliation never proves dispatch or authorizes a queue operation.
"""

from contextlib import contextmanager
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


@contextmanager
def _frozen_history(source, target):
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
        yield db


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
    with _frozen_history(source, target) as db:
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


@dataclass(frozen=True, repr=False)
class PendingV2:
    tenant: UUID
    snapshot: UUID
    queue_id: str
    action: str
    requester: UUID
    requested_at: datetime
    request_audit: UUID


@dataclass(frozen=True, repr=False)
class QueueHistoryV2:
    """All tenant reviews across snapshots at an independently approved cutoff."""

    tenant: UUID
    captured: datetime
    decisions: tuple[DecisionV1, ...]
    pending: tuple[PendingV2, ...]

    def expected(self):
        if (
            type(self.tenant) is not UUID
            or not self.tenant.int
            or type(self.captured) is not datetime
            or self.captured.utcoffset() is None
            or type(self.decisions) is not tuple
            or type(self.pending) is not tuple
            or not (self.decisions or self.pending)
        ):
            raise ValueError("Complete queue review evidence required")
        reviews, requests, decisions, legacy = {}, {}, {}, set()
        for item in self.decisions:
            if type(item) is not DecisionV1:
                raise ValueError("Expected reviewed decisions")
            item.validate(self.tenant)
            if item.decided_at > self.captured or item.decision_audit in decisions:
                raise ValueError("Late or repeated decision")
            decisions[item.decision_audit] = item.event()
        if any(type(item) is not PendingV2 for item in self.pending):
            raise ValueError("Expected pending review evidence")
        for item in (*self.decisions, *self.pending):
            if (
                not all(
                    type(x) is UUID and x.int
                    for x in (
                        item.tenant,
                        item.snapshot,
                        item.requester,
                        item.request_audit,
                    )
                )
                or item.tenant != self.tenant
                or type(item.queue_id) is not str
                or not re.fullmatch(r"[A-F0-9]{5,32}", item.queue_id)
                or item.action not in ("retry", "delete")
                or type(item.requested_at) is not datetime
                or item.requested_at.utcoffset() is None
                or item.requested_at > self.captured
            ):
                raise ValueError("Invalid request or cutoff")
            key = item.snapshot, item.queue_id
            event = item.queue_id, item.requested_at
            if (
                key in reviews
                or event in legacy
                or item.request_audit in requests
                or item.request_audit in decisions
            ):
                raise ValueError("Ambiguous review or reused audit")
            legacy.add(event)
            reviews[key] = (item.requester, item.action, item.requested_at)
            requests[item.request_audit] = dict(
                id=item.request_audit,
                tenant_id=item.tenant,
                resource=item.queue_id,
                actor=item.requester,
                action="queue.review." + item.action,
                created_at=item.requested_at,
            )
        return reviews, requests, decisions


def _compare_tenant(db, tenant, expected):
    """Return missing decisions only. Fail on every other kind of difference."""
    reviews, requests, decisions = (part.copy() for part in expected)
    if (
        db.scalar(select(Account.tenant_id).where(Account.tenant_id == tenant))
        != tenant
    ):
        raise ValueError("Missing review tenant")
    query = select(QueueReview.__table__).where(QueueReview.tenant_id == tenant)
    with db.execute(query.execution_options(yield_per=128)) as stream:
        for row in stream:
            if reviews.pop((row.snapshot_id, row.queue_id), None) != (
                row.actor,
                row.action,
                row.created_at,
            ):
                raise ValueError("Unexpected tenant review")
    # The status endpoint checks the resource prefix even if an event has
    # lost its queue action. Never certify a history it would refuse to read.
    query = select(Audit.__table__).where(
        Audit.tenant_id == tenant,
        Audit.action.startswith("queue.")
        | Audit.resource.regexp_match(r"^[0-9a-f-]{36}/[A-F0-9]{5,32}/"),
    )
    with db.execute(query.execution_options(yield_per=128)) as stream:
        for row in stream.mappings():
            pool = requests if row.id in requests else decisions
            if pool.pop(row.id, None) != row:
                raise ValueError("Unexpected queue receipt")
    if reviews or requests:
        raise ValueError("Missing review or request receipt")
    return list(decisions.values())


def reconcile_history(source, target, approved: QueueHistoryV2, *, apply=False):
    """Preview by default. Only insert missing decision audits, never touch the queue."""
    if (
        type(approved) is not QueueHistoryV2
        or type(apply) is not bool
        or source.dialect.name != "postgresql"
        or target.dialect.name != "postgresql"
        or not target.in_transaction()
        or getattr(target.connection.driver_connection, "autocommit", None) is not False
        or source.get_execution_options().get("schema_translate_map")
        or target.get_execution_options().get("schema_translate_map")
        or target.scalar(text("SHOW transaction_isolation")) != "read committed"
    ):
        raise ValueError(
            "Expected reviewed queue history and current target transaction"
        )
    expected = approved.expected()
    tenant = approved.tenant
    with _frozen_history(source, target) as db:
        if _compare_tenant(db, tenant, expected):
            raise ValueError("Incomplete decision source")
    with target.begin_nested():
        # Keep the same locks in preview so that the two reads cannot straddle
        # a concurrent reviewer commit under READ COMMITTED.
        _verify_history(target, writing=True)
        missing = _compare_tenant(target, tenant, expected)
        if missing and apply:
            target.execute(Audit.__table__.insert(), missing)
            if _compare_tenant(target, tenant, expected):
                raise ValueError("Unreconciled decision history")
        return dict(
            decisions=len(approved.decisions),
            pending=len(approved.pending),
            missing=len(missing),
            inserted=len(missing) if apply else 0,
        )
