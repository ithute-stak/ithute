"""Offline validation of plain scheduled messages. Never log message values."""

from base64 import b64decode, b64encode
from binascii import Error
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from uuid import UUID


def _header(value, limit):
    return (
        type(value) is str
        and 0 < len(value) <= limit
        and value.isprintable()
        and bool(value.strip())
    )


def _canonical(data, parts):
    # Each block ends on a quartet boundary. Only the very last block may
    # contain padding. Round-trip validation also rejects nonzero padding bits.
    block = 65536
    if not data or len(data) % 4 or data.find("=", 0, len(data) - 2) != -1:
        return False
    digest = sha256() if parts is not None else None
    size = 0
    for start in range(0, len(data), block):
        piece = data[start : start + block]
        try:
            raw = b64decode(piece, validate=True)
        except (Error, ValueError):
            return False
        if b64encode(raw).decode("ascii") != piece:
            return False
        if digest is not None:
            digest.update(raw)
            size += len(raw)
    if digest is not None:
        parts.append((size, digest.hexdigest()))
    return True


def require_content(fields):
    """Check stored shape and scheduler limits before comparing two copies."""
    _check(fields, None)


def _check(fields, parts):
    for key in ("to_json", "cc_json", "bcc_json"):
        values = fields[key]
        if (
            type(values) is not list
            or (key == "to_json" and not values)
            or len(values) > 100
            or any(not _header(value, 320) for value in values)
        ):
            raise ValueError("Invalid scheduled recipient list")
    if (
        type(fields["subject"]) is not str
        or len(fields["subject"]) > 998
        or any(c in fields["subject"] for c in "\r\n")
        or any(
            type(fields[key]) is not str or len(fields[key]) > 2_000_000
            for key in ("body_html", "body_text")
        )
    ):
        raise ValueError("Invalid scheduled message")
    attachments = fields["attachments_json"]
    if type(attachments) is not list or len(attachments) > 20:
        raise ValueError("Invalid scheduled attachments")
    remaining = 22_000_000
    for item in attachments:
        if (
            type(item) is not dict
            or item.keys() != {"filename", "content_type", "content_b64"}
            or not _header(item["filename"], 255)
            or not _header(item["content_type"], 255)
            or type(item["content_b64"]) is not str
        ):
            raise ValueError("Unsupported scheduled attachment")
        data = item["content_b64"]
        remaining -= len(data)
        if remaining < 0 or not _canonical(data, parts):
            raise ValueError("Invalid scheduled attachment data")


@dataclass(frozen=True, repr=False)
class ContentV1:
    """Private evidence from an independent source, never a dispatch receipt."""

    job: UUID
    digest: str
    lengths: tuple[int, ...]

    def validate(self):
        if (
            type(self.job) is not UUID
            or not self.job.int
            or type(self.digest) is not str
            or not re.fullmatch("[a-f0-9]{64}", self.digest)
            or type(self.lengths) is not tuple
            or len(self.lengths) > 20
            or any(type(n) is not int or n < 1 for n in self.lengths)
            or sum(self.lengths) > 16_500_000
        ):
            raise ValueError("Invalid content evidence")


def measure_content(tenant, fields):
    """Bind scope, schedule and ordered message fields to decoded attachment bytes."""
    parts = []
    _check(fields, parts)
    job, mailbox, account = (
        fields[k] for k in ("id", "mailbox_id", "connected_account_id")
    )
    when = fields["scheduled_at"]
    if (
        any(type(v) is not UUID or not v.int for v in (tenant, job, mailbox))
        or account is not None
        and (type(account) is not UUID or not account.int)
        or type(when) is not datetime
        or when.utcoffset() is None
        or type(fields["request_read_receipt"]) is not bool
    ):
        raise ValueError("Invalid scheduled content scope")
    record = [
        "imail.content.v1",
        str(tenant),
        str(job),
        str(mailbox),
        str(account) if account is not None else None,
        when.astimezone(timezone.utc).isoformat(timespec="microseconds"),
        fields["to_json"],
        fields["cc_json"],
        fields["bcc_json"],
        fields["subject"],
        fields["body_text"],
        fields["body_html"],
        fields["request_read_receipt"],
        [
            [item["filename"], item["content_type"], size, digest]
            for item, (size, digest) in zip(
                fields["attachments_json"], parts, strict=True
            )
        ],
    ]
    data = json.dumps(record, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return ContentV1(job, sha256(data).hexdigest(), tuple(n for n, _ in parts))
