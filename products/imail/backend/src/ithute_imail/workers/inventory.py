"""Offline, read-only inventory of one tenant's scheduled mail in two frozen stores.

Only counts leave the comparison. No credential fields are loaded. This cannot
validate authority, establish delivery or authorize a restart.
"""

from collections import Counter
from contextlib import closing
import json
from uuid import UUID

from sqlalchemy import select, text

from ..persistence import models as m


def _jobs(db, tenant):
    job, box, account = m.ScheduledMail, m.Mailbox, m.ConnectedMailAccount
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    if db.scalar(select(box.id).where(box.tenant_id == tenant).limit(1)) is None:
        raise ValueError("Tenant mailbox scope missing")
    statement = (
        select(
            job.id,
            job.mailbox_id,
            box.address,
            box.domain_id,
            box.created_by_user_id,
            box.created_at.label("mailbox_created"),
            box.password_changed_at,
            box.status.label("mailbox_status"),
            box.storage_type,
            job.connected_account_id,
            job.source_key,
            account.id.label("linked"),
            account.address.label("external_address"),
            account.provider,
            account.created_at.label("account_created"),
            account.auth_type,
            account.smtp_host,
            account.smtp_port,
            account.smtp_security,
            account.status.label("account_status"),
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
            job.error.is_not(None).label("has_error"),
            job.auth_secret_encrypted.is_not(None).label("has_secret"),
        )
        .select_from(job)
        .join(box, job.mailbox_id == box.id)
        .outerjoin(
            account,
            (account.id == job.connected_account_id)
            & (account.tenant_id == tenant)
            & (account.mailbox_id == box.id),
        )
        .where(box.tenant_id == tenant)
        .order_by(job.id)
        .execution_options(yield_per=1)
    )
    with db.execute(statement) as result:
        yield from result.mappings()


def _state(row):
    if (
        row.mailbox_status != m.MailboxStatus.active
        or row.storage_type != m.MailboxStorageType.internal
        or row.connected_account_id != row.linked
        or (row.linked is not None and row.account_status != "active")
        or row.source_key != (str(row.linked) if row.linked else "hosted")
        or row.has_error
        or not all(
            isinstance(value, list)
            for value in (row.to_json, row.cc_json, row.bcc_json, row.attachments_json)
        )
        or any(
            not isinstance(item, dict) or any(k.startswith("invoice_") for k in item)
            for item in row.attachments_json
        )
    ):
        return "unsupported"
    if row.status in ("queued", "sending") and row.has_secret and row.sent_at is None:
        return row.status
    if (
        row.status == "sent"
        and not row.has_secret
        and row.sent_at is not None
        and row.sent_at >= max(row.scheduled_at, row.created_at)
    ):
        return "sent"
    return "unsupported"


def _classify(left, right):
    if any(
        left[key] != right[key]
        for key in (
            "mailbox_id",
            "address",
            "domain_id",
            "created_by_user_id",
            "mailbox_created",
            "password_changed_at",
            "connected_account_id",
            "source_key",
            "external_address",
            "provider",
            "account_created",
            "auth_type",
            "smtp_host",
            "smtp_port",
            "smtp_security",
        )
    ):
        return "owner_changed"
    before, after = _state(left), _state(right)
    if "unsupported" in (before, after):
        return "unsupported"
    if any(
        left[key] != right[key]
        for key in (
            "created_at",
            "scheduled_at",
            "subject",
            "body_text",
            "body_html",
            "request_read_receipt",
        )
    ) or any(
        json.dumps(left[key], sort_keys=True, allow_nan=False)
        != json.dumps(right[key], sort_keys=True, allow_nan=False)
        for key in ("to_json", "cc_json", "bcc_json", "attachments_json")
    ):
        return "content_changed"
    if before in ("queued", "sending") and after == "sent":
        return "needs_receipt"
    if before != after or left.sent_at != right.sent_at:
        return "state_changed"
    return "matching_sent" if before == "sent" else "unresolved_" + before


def queue_inventory(restored, newer, tenant: UUID) -> dict[str, int]:
    """Merge two UUID-ordered streams without retaining a mailbox in memory."""
    if type(tenant) is not UUID or not tenant.int or restored is newer:
        raise ValueError("Distinct snapshots and explicit tenant required")
    counts = Counter()
    with (
        restored.connect() as a,
        newer.connect() as b,
        a.begin(),
        b.begin(),
        closing(_jobs(a, tenant)) as old,
        closing(_jobs(b, tenant)) as new,
    ):
        left, right = next(old, None), next(new, None)
        while left is not None or right is not None:
            if right is None or (left is not None and left.id < right.id):
                counts["restore_only"] += 1
                left = next(old, None)
            elif left is None or right.id < left.id:
                counts["newer_only"] += 1
                right = next(new, None)
            else:
                counts[_classify(left, right)] += 1
                left, right = next(old, None), next(new, None)
    return dict(counts)
