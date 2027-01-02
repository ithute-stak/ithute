"""Offline receipt approval for a single reviewed iMail restore.

The verifier takes its trust policy from the operator independently of the
signed evidence. No signing key, transport client or database URL lives here.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from uuid import UUID

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from ithute_imail.workers.content import ContentV1
from ithute_imail.workers.recovery import (
    AcceptanceV1,
    DeliveryReviewV1,
    RelayV1,
    SenderV1,
    reconcile_approved_delivery,
)


def _time(value):
    if type(value) is not datetime or value.utcoffset() is None:
        raise ValueError("Aware receipt timestamp required")
    return value.astimezone(timezone.utc)


def _id(value):
    if type(value) is not UUID or not value.int:
        raise ValueError("Receipt identifier required")
    return value.hex


def _stamp(value):
    return _time(value).isoformat(timespec="microseconds")


def _label(value):
    if type(value) is not str or not value.strip() or not value.isprintable():
        raise ValueError("Invalid sender field")
    return value


@dataclass(frozen=True, repr=False)
class AuthorityV1:
    """Independently pinned reviewer and scope. Replace the pin on revocation."""

    tenant: UUID
    rehearsal: UUID
    reviewer: UUID
    public_key: bytes
    valid_from: datetime
    valid_until: datetime


@dataclass(frozen=True, repr=False)
class ApprovalV1:
    delivery: DeliveryReviewV1
    reviewed_at: datetime
    expires_at: datetime
    signature: bytes


def approval_bytes(policy, delivery, reviewed_at, expires_at):
    """Deterministic private signing input. Do not log it or store it in source."""
    if (
        type(policy) is not AuthorityV1
        or type(delivery) is not DeliveryReviewV1
        or type(delivery.sender) is not SenderV1
        or type(delivery.receipt) is not AcceptanceV1
        or type(delivery.content) is not ContentV1
    ):
        raise ValueError("Expected complete receipt and trusted policy")
    receipt, sender, content = delivery.receipt, delivery.sender, delivery.content
    content.validate()
    relay = sender.relay
    if (
        receipt.tenant != policy.tenant
        or receipt.job != content.job
        or not _time(policy.valid_from)
        <= _time(reviewed_at)
        < _time(expires_at)
        <= _time(policy.valid_until)
        or not _time(sender.mailbox_created)
        <= _time(sender.password_changed)
        <= _time(sender.job_created)
        <= _time(receipt.sent_at)
        <= _time(reviewed_at)
        or (receipt.account is None) != (relay is None)
    ):
        raise ValueError("Mismatched receipt scope or dates")
    route = None
    if relay is not None:
        if (
            type(relay) is not RelayV1
            or type(relay.smtp_port) is not int
            or not 1 <= relay.smtp_port <= 65535
            or not _time(sender.mailbox_created)
            <= _time(relay.created)
            <= _time(sender.job_created)
        ):
            raise ValueError("Invalid receipt route")
        route = [
            _id(receipt.account),
            _label(relay.address),
            _label(relay.provider),
            _stamp(relay.created),
            _label(relay.auth_type),
            _label(relay.smtp_host),
            relay.smtp_port,
            _label(relay.smtp_security),
        ]
    data = [
        "ithute.imail.offline.acceptance.v1",
        _id(policy.tenant),
        _id(policy.rehearsal),
        _id(policy.reviewer),
        _stamp(reviewed_at),
        _stamp(expires_at),
        _id(receipt.mailbox),
        _id(receipt.job),
        _stamp(receipt.sent_at),
        _id(sender.domain),
        _id(sender.creator),
        _label(sender.address),
        _stamp(sender.mailbox_created),
        _stamp(sender.password_changed),
        _stamp(sender.job_created),
        route,
        content.digest,
        content.lengths,
    ]
    return json.dumps(
        data, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def verify_approval(policy, approval, now):
    if type(approval) is not ApprovalV1 or type(policy) is not AuthorityV1:
        raise ValueError("Expected a versioned approval and trusted policy")
    material = approval_bytes(
        policy, approval.delivery, approval.reviewed_at, approval.expires_at
    )
    _verify_signature(policy, approval, now, material)
    return approval.delivery


def _verify_signature(policy, approval, now, material):
    if (
        not _time(approval.reviewed_at) <= _time(now) < _time(approval.expires_at)
        or type(policy.public_key) is not bytes
        or len(policy.public_key) != 32
        or type(approval.signature) is not bytes
        or len(approval.signature) != 64
    ):
        raise ValueError("Invalid or expired receipt approval")
    try:
        Ed25519PublicKey.from_public_bytes(policy.public_key).verify(
            approval.signature, material
        )
    except InvalidSignature:
        raise ValueError("Unverified receipt approval") from None


def reconcile_signed(db, newer, policy, approval, authority, *, apply=False):
    """Verify before touching either store. Preserve the caller's transaction."""
    review = verify_approval(policy, approval, datetime.now(timezone.utc))
    if not db.in_transaction() or type(apply) is not bool:
        raise ValueError("Caller-owned receipt transaction required")
    if db.connection().connection.driver_connection.autocommit is not False:
        raise ValueError("Autocommit is not allowed")
    with db.begin_nested():
        outcome = reconcile_approved_delivery(db, newer, review, authority, apply=apply)
        # A row lock may have delayed the write beyond the approval window.
        verify_approval(policy, approval, datetime.now(timezone.utc))
        return outcome


@dataclass(frozen=True, repr=False)
class RecipientV2:
    """One private transport outcome. Keep the original envelope spelling."""

    address: str
    outcome: str


@dataclass(frozen=True, repr=False)
class EnvelopeV2:
    delivery: DeliveryReviewV1
    to: tuple[RecipientV2, ...]
    cc: tuple[RecipientV2, ...]
    bcc: tuple[RecipientV2, ...]
    reviewed_at: datetime
    expires_at: datetime
    signature: bytes


def envelope_bytes(policy, approval):
    """Bind a versioned reviewer decision to all three ordered recipient lists."""
    if type(policy) is not AuthorityV1 or type(approval) is not EnvelopeV2:
        raise ValueError("Expected a v2 envelope and trusted authority")
    base = approval_bytes(
        policy, approval.delivery, approval.reviewed_at, approval.expires_at
    )
    from email_validator import validate_email

    groups = []
    seen = set()
    for group in (approval.to, approval.cc, approval.bcc):
        if type(group) is not tuple or len(group) > 100:
            raise ValueError("Invalid envelope group")
        entries = []
        for item in group:
            if (
                type(item) is not RecipientV2
                or type(item.address) is not str
                or not 0 < len(item.address) <= 320
                or item.address.strip() != item.address
                or not item.address.isprintable()
                or item.address.casefold() in seen
                or type(item.outcome) is not str
                or item.outcome not in ("accepted", "refused", "unknown")
            ):
                raise ValueError("Ambiguous recipient evidence")
            try:
                normalized = validate_email(
                    item.address, check_deliverability=False
                ).normalized
            except ValueError:
                raise ValueError("Invalid recipient evidence") from None
            if normalized != item.address:
                raise ValueError("Expected an exact normalized mailbox")
            seen.add(item.address.casefold())
            entries.append([item.address, item.outcome])
        groups.append(entries)
    if not approval.to:
        raise ValueError("Missing primary recipient evidence")
    return json.dumps(
        ["ithute.imail.offline.envelope.v2", base.decode("utf-8"), *groups],
        ensure_ascii=True,
        separators=(",", ":"),
    ).encode("ascii")


def verify_envelope(policy, approval, now):
    _verify_signature(policy, approval, now, envelope_bytes(policy, approval))
    groups = (approval.to, approval.cc, approval.bcc)
    if any(entry.outcome != "accepted" for group in groups for entry in group):
        raise ValueError("Incomplete transport acceptance")
    return tuple([entry.address for entry in group] for group in groups)


def reconcile_envelope(db, newer, policy, approval, authority, *, apply=False):
    """An incomplete or ambiguous acceptance must leave the entire job untouched."""
    from sqlalchemy import select
    from ithute_imail.persistence.models import ScheduledMail

    groups = verify_envelope(policy, approval, datetime.now(timezone.utc))
    if not db.in_transaction() or type(apply) is not bool:
        raise ValueError("Caller-owned receipt transaction required")
    if db.connection().connection.driver_connection.autocommit is not False:
        raise ValueError("Autocommit is not allowed")
    # SQLAlchemy flushes pending changes before establishing a savepoint.
    if db.new or db.deleted or db.dirty:
        raise ValueError("Clean receipt session required")
    review = approval.delivery
    with db.begin_nested():
        # The existing review checks both stores, validates owner and content,
        # and locks the target row for the rest of the caller's transaction.
        outcome = reconcile_approved_delivery(db, newer, review, authority, apply=False)
        current = db.execute(
            select(
                ScheduledMail.to_json, ScheduledMail.cc_json, ScheduledMail.bcc_json
            ).where(
                ScheduledMail.id == review.receipt.job,
                ScheduledMail.mailbox_id == review.receipt.mailbox,
            )
        ).one()
        if tuple(current) != groups:
            raise ValueError("Recipient evidence differs from the scheduled envelope")
        if apply and outcome == "would_reconcile":
            outcome = reconcile_approved_delivery(
                db, newer, review, authority, apply=True
            )
        verify_envelope(policy, approval, datetime.now(timezone.utc))
        return outcome
