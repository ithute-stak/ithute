"""Offline reconciliation of independently confirmed scheduled-mail acceptances.

An authenticated operator supplies matching evidence from an approved newer
snapshot. No provider calls, automatic imports, retries or commits. Workers must
remain stopped until every potentially replayable row is accounted for.
"""

from dataclasses import dataclass
from datetime import datetime
import json
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..persistence import models as m
from .content import ContentV1, measure_content, require_content
from .inventory import (
    MailScopeV1,
    _compare,
    _require_queue_schema,
    _require_transaction,
)


@dataclass(frozen=True, repr=False)
class AcceptanceV1:
    tenant: UUID
    mailbox: UUID
    account: UUID | None
    job: UUID
    sent_at: datetime


@dataclass(frozen=True, repr=False)
class RelayV1:
    address: str
    provider: str
    created: datetime
    auth_type: str
    smtp_host: str
    smtp_port: int
    smtp_security: str


@dataclass(frozen=True, repr=False)
class SenderV1:
    """Externally reviewed sender metadata. No credentials or provider tokens."""

    domain: UUID
    creator: UUID
    address: str
    mailbox_created: datetime
    password_changed: datetime
    job_created: datetime
    relay: RelayV1 | None

    def check(self, receipt, fields):
        self.check_metadata(receipt.account, receipt.sent_at, fields)

    def check_metadata(self, account, as_of, fields):
        if any(
            type(key) is not UUID or not key.int for key in (self.domain, self.creator)
        ) or (self.relay is None) != (account is None):
            raise ValueError("Incomplete sender evidence")
        relay = self.relay
        expected = dict(
            domain_id=self.domain,
            created_by_user_id=self.creator,
            address=self.address,
            mailbox_created=self.mailbox_created,
            password_changed_at=self.password_changed,
            created_at=self.job_created,
        )
        if relay is not None:
            if (
                type(relay) is not RelayV1
                or type(relay.smtp_port) is not int
                or not 1 <= relay.smtp_port <= 65535
            ):
                raise ValueError("Invalid relay evidence")
            expected.update(
                external_address=relay.address,
                provider=relay.provider,
                account_created=relay.created,
                auth_type=relay.auth_type,
                smtp_host=relay.smtp_host,
                smtp_port=relay.smtp_port,
                smtp_security=relay.smtp_security,
            )
        for key, value in expected.items():
            if (
                type(value) is not type(fields[key])
                or fields[key] != value
                or (
                    type(value) is str
                    and (not value.strip() or not value.isprintable())
                )
                or (type(value) is datetime and value.utcoffset() is None)
            ):
                raise ValueError("Sender differs from independent evidence")
        if (
            not self.mailbox_created
            <= self.password_changed
            <= self.job_created
            <= as_of
            or (
                relay is not None
                and not self.mailbox_created <= relay.created <= self.job_created
            )
        ):
            raise ValueError("Invalid sender chronology")


@dataclass(frozen=True, repr=False)
class JobReviewV1:
    """Private evidence for a single job, including one without a receipt."""

    content: ContentV1
    sender: SenderV1
    state: str
    sent_at: datetime | None = None


@dataclass(frozen=True, repr=False)
class QueueReviewV1:
    scope: MailScopeV1
    captured: datetime
    jobs: tuple[JobReviewV1, ...]

    def prepare(self, tenant):
        if (
            type(self.captured) is not datetime
            or self.captured.utcoffset() is None
            or type(self.scope) is not MailScopeV1
            or type(self.jobs) is not tuple
        ):
            raise ValueError("Immutable queue snapshot evidence required")
        self.scope.validate(tenant)
        index = {}
        for item in self.jobs:
            if (
                type(item) is not JobReviewV1
                or type(item.sender) is not SenderV1
                or type(item.content) is not ContentV1
                or type(item.state) is not str
                or item.state not in ("sent", "sending", "queued")
            ):
                raise ValueError("Invalid job review")
            item.content.validate()
            if item.content.job in index:
                raise ValueError("Duplicate queue evidence")
            if item.state == "sent":
                if (
                    type(item.sent_at) is not datetime
                    or item.sent_at.utcoffset() is None
                    or item.sent_at > self.captured
                ):
                    raise ValueError("Unverified sent time")
            elif item.sent_at is not None:
                raise ValueError("Unexpected acceptance time")
            index[item.content.job] = item
        if index.keys() != {job for job, _, _ in self.scope.jobs}:
            raise ValueError("Incomplete queue review")

        def check(row, state):
            entry = index[row.id]
            if entry.state != state or entry.sent_at != row.sent_at:
                raise ValueError("Queue state differs from review")
            entry.sender.check_metadata(
                row.connected_account_id, entry.sent_at or self.captured, row
            )

        return {key: entry.content for key, entry in index.items()}, check


def verify_queue_reviews(restored, newer, tenant, before, after):
    """Offline only. Agreement cannot authorise dispatch or establish delivery."""
    if (
        type(tenant) is not UUID
        or not tenant.int
        or restored is newer
        or type(before) is not QueueReviewV1
        or type(after) is not QueueReviewV1
    ):
        raise ValueError("Distinct snapshots and tenant reviews required")
    prior, old_check = before.prepare(tenant)
    later, new_check = after.prepare(tenant)
    if before.captured > after.captured:
        raise ValueError("Reversed queue timeline")
    return _compare(
        restored,
        newer,
        tenant,
        before.scope,
        after.scope,
        prior,
        later,
        old_check,
        new_check,
    )


@dataclass(frozen=True, repr=False)
class DeliveryReviewV1:
    receipt: AcceptanceV1
    sender: SenderV1
    content: ContentV1


def _message(db, receipt, evidence, *, lock, sender=None):
    box, account, job = m.Mailbox, m.ConnectedMailAccount, m.ScheduledMail
    query = (
        select(
            box.domain_id,
            box.address,
            box.created_by_user_id,
            box.created_at.label("mailbox_created"),
            box.password_changed_at,
            job.source_key,
            job.created_at,
            job.scheduled_at,
            job.to_json,
            job.cc_json,
            job.bcc_json,
            job.subject,
            job.body_text,
            job.body_html,
            job.attachments_json,
            job.request_read_receipt,
            job.status,
            job.sent_at,
            job.error,
            job.auth_secret_encrypted.is_not(None).label("has_secret"),
        )
        .join_from(job, box, box.id == job.mailbox_id)
        .where(
            box.id == receipt.mailbox,
            box.tenant_id == receipt.tenant,
            box.status == m.MailboxStatus.active,
            box.storage_type == m.MailboxStorageType.internal,
            job.id == receipt.job,
            job.connected_account_id == receipt.account,
        )
    )
    if receipt.account is not None:
        query = (
            query.add_columns(
                account.address.label("external_address"),
                account.provider,
                account.created_at.label("account_created"),
                account.auth_type,
                account.smtp_host,
                account.smtp_port,
                account.smtp_security,
            )
            .join_from(job, account, account.id == job.connected_account_id)
            .where(
                account.mailbox_id == receipt.mailbox,
                account.tenant_id == receipt.tenant,
                account.status == "active",
            )
        )
    result = (
        db.execute(query.with_for_update() if lock else query).mappings().one_or_none()
    )
    if result is None:
        raise ValueError("Missing or mismatched message owner")
    fields = dict(result)
    if sender is not None:
        sender.check(receipt, fields)
    if evidence is None:
        require_content(fields)
    elif (
        measure_content(
            receipt.tenant,
            dict(
                fields,
                id=receipt.job,
                mailbox_id=receipt.mailbox,
                connected_account_id=receipt.account,
            ),
        )
        != evidence
    ):
        raise ValueError("Message does not match independent content evidence")
    status, sent, error, secret = (
        fields.pop(key) for key in ("status", "sent_at", "error", "has_secret")
    )
    if (
        fields["source_key"] != (str(receipt.account) if receipt.account else "hosted")
        or receipt.sent_at < max(fields["created_at"], fields["scheduled_at"])
        or error is not None
    ):
        raise ValueError("Message requires independent review")
    # JSON preserves the distinction between e.g. false and 0. Never log the result.
    for key in ("to_json", "cc_json", "bcc_json", "attachments_json"):
        fields[key] = json.dumps(fields[key], sort_keys=True, allow_nan=False)
    return fields, (status, sent, secret)


def reconcile_acceptance(db, newer, receipt, authority, *, apply=False):
    """Check one receipt against a frozen newer store and the isolated restore."""
    return _reconcile(db, newer, receipt, authority, None, apply)


def reconcile_reviewed_acceptance(
    db, newer, receipt, authority, *, evidence, apply=False
):
    """Recheck externally reviewed bytes under lock, including on exact replay."""
    if type(evidence) is not ContentV1:
        raise ValueError("Independent content evidence required")
    evidence.validate()
    return _reconcile(db, newer, receipt, authority, evidence, apply)


def _approved(review):
    if (
        type(review) is not DeliveryReviewV1
        or type(review.content) is not ContentV1
        or type(review.sender) is not SenderV1
        or type(review.receipt) is not AcceptanceV1
        or review.content.job != review.receipt.job
    ):
        raise ValueError("Complete delivery approval required")
    review.content.validate()
    _acceptance(review.receipt)
    return review


def reconcile_approved_delivery(db, newer, review, authority, *, apply=False):
    """Require independent sender, content and acceptance evidence on both sides."""
    _approved(review)
    return _reconcile(
        db, newer, review.receipt, authority, review.content, apply, review.sender
    )


def _acceptance(receipt):
    if (
        type(receipt) is not AcceptanceV1
        or any(
            type(key) is not UUID or not key.int
            for key in (receipt.tenant, receipt.mailbox, receipt.job)
        )
        or (
            receipt.account is not None
            and (type(receipt.account) is not UUID or not receipt.account.int)
        )
        or type(receipt.sent_at) is not datetime
        or receipt.sent_at.utcoffset() is None
    ):
        raise ValueError("Explicit transaction and scoped acceptance required")


def _transaction(db, apply):
    if not db.in_transaction() or type(apply) is not bool:
        raise ValueError("Explicit transaction and scoped acceptance required")
    _require_transaction(db.connection(), snapshot=False)


def _reconcile(db, newer, receipt, authority, evidence, apply, sender=None):
    _acceptance(receipt)
    _transaction(db, apply)
    expected = ("sent", receipt.sent_at, False)
    with Session(newer) as source, source.begin():
        _require_transaction(source.connection(), snapshot=True)
        _require_queue_schema(source)
        origin = source.scalar(text("SELECT current_database()"))
        original, state = _message(source, receipt, evidence, lock=False, sender=sender)
        if state != expected:
            raise ValueError("Missing authoritative sent record")
    with db.begin_nested():
        _target(db, origin)
        return _apply_approved(
            db, receipt, authority, evidence, apply, sender, original, expected
        )


def _target(db, origin):
    if db.scalar(text("SELECT current_database()")) == origin:
        raise ValueError("Separately named frozen mail stores required")
    # Block new write hooks until the caller finishes. Separate workers
    # can still compete on the same job under its ordinary row lock.
    db.execute(
        text("LOCK TABLE ONLY public.scheduled_mail IN ROW EXCLUSIVE MODE NOWAIT")
    )
    _require_queue_schema(db)


def _apply_approved(db, receipt, authority, evidence, apply, sender, original, expected):
    fields, state = _message(db, receipt, evidence, lock=True, sender=sender)
    if fields != original:
        raise ValueError("Message content or sender changed")
    if state == expected:
        return "matched"
    if state not in (("queued", None, True), ("sending", None, True)):
        raise ValueError("Conflicting local delivery state")
    row = db.get(m.ScheduledMail, receipt.job, populate_existing=True)
    owner = db.get(m.Mailbox, receipt.mailbox, populate_existing=True)
    if not row.auth_secret_encrypted.startswith(authority.prefix):
        raise ValueError("Missing local authority")
    authority.verify(db, row, owner)
    if not apply:
        return "would_reconcile"
    row.status = "sent"
    row.sent_at = receipt.sent_at
    row.auth_secret_encrypted = None
    db.flush()
    if _message(db, receipt, evidence, lock=True, sender=sender) != (
        original,
        expected,
    ):
        raise ValueError("Receipt reconciliation failed")
    return "reconciled"


def _approval_batch(tenant, approvals):
    """Validate the bounded v1 batch before looking up any source records."""
    if (type(tenant) is not UUID or not tenant.int
            or type(approvals) is not tuple or not 1 <= len(approvals) <= 128):
        raise ValueError("Bounded immutable tenant approvals required")
    seen = set()
    for item in approvals:
        _approved(item)
        receipt = item.receipt
        if receipt.tenant != tenant or receipt.job in seen:
            raise ValueError("Mixed tenant or duplicate delivery approval")
        seen.add(receipt.job)
    # All callers acquire mailbox and job row locks in the same order,
    # independent of the order in which approved receipts were submitted.
    return tuple(sorted(approvals, key=lambda item: (
        item.receipt.mailbox.int,
        item.receipt.job.int,
    )))


def reconcile_approved_deliveries(db, newer, tenant, approvals, authority, *, apply=False):
    """Offline v1 batch; no dispatch, implicit commit or permission to restart.

    Keep workers stopped and supply a separately frozen, independently approved
    newer snapshot. Each receipt already binds sender, content and accepted time.
    One read-only repeatable-read snapshot and one target savepoint cover the
    entire explicitly approved batch. A late failure cannot leave earlier rows
    updated even if the caller catches the error and commits its transaction.
    Unlisted, uncertain jobs remain untouched; the counts are not a queue-wide
    delivery claim. Input size is deliberately bounded; no contents are logged.
    """
    ordered = _approval_batch(tenant, approvals)
    _transaction(db, apply)
    # begin_nested() flushes pending ORM work. Never sweep unrelated caller
    # changes into a recovery batch or let a failed batch conceal that flush.
    if db.new or db.dirty or db.deleted:
        raise ValueError("Clean recovery transaction required")
    counts = {"matched": 0, "would_reconcile": 0, "reconciled": 0}
    with db.begin_nested(), Session(newer) as source, source.begin():
        _require_transaction(source.connection(), snapshot=True)
        _require_queue_schema(source)
        origin = source.scalar(text("SELECT current_database()"))
        _target(db, origin)
        for item in ordered:
            receipt = item.receipt
            expected = ("sent", receipt.sent_at, False)
            original, state = _message(
                source, receipt, item.content, lock=False, sender=item.sender
            )
            if state != expected:
                raise ValueError("Missing authoritative sent record")
            result = _apply_approved(
                db, receipt, authority, item.content, apply, item.sender,
                original, expected,
            )
            counts[result] += 1
    return {key: count for key, count in counts.items() if count}
