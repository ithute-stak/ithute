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


@dataclass(frozen=True, repr=False)
class AcceptanceV1:
    tenant: UUID
    mailbox: UUID
    account: UUID | None
    job: UUID
    sent_at: datetime


def _message(db, receipt, evidence, *, lock):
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


def _reconcile(db, newer, receipt, authority, evidence, apply):
    if (
        not db.in_transaction()
        or type(apply) is not bool
        or type(receipt) is not AcceptanceV1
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
    expected = ("sent", receipt.sent_at, False)
    with Session(newer) as source, source.begin():
        source.execute(
            text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        )
        original, state = _message(source, receipt, evidence, lock=False)
        if state != expected:
            raise ValueError("Missing authoritative sent record")
    with db.begin_nested():
        fields, state = _message(db, receipt, evidence, lock=True)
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
        if _message(db, receipt, evidence, lock=True) != (original, expected):
            raise ValueError("Receipt reconciliation failed")
        return "reconciled"
