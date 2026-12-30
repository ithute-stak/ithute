"""Offline validation of plain scheduled messages. Never log message values."""

from base64 import b64decode, b64encode
from binascii import Error


def _header(value, limit):
    return (
        type(value) is str
        and 0 < len(value) <= limit
        and value.isprintable()
        and bool(value.strip())
    )


def _canonical(data):
    # Each block ends on a quartet boundary. Only the very last block may
    # contain padding. Round-trip validation also rejects nonzero padding bits.
    block = 65536
    if not data or len(data) % 4 or data.find("=", 0, len(data) - 2) != -1:
        return False
    for start in range(0, len(data), block):
        piece = data[start : start + block]
        try:
            raw = b64decode(piece, validate=True)
        except (Error, ValueError):
            return False
        if b64encode(raw).decode("ascii") != piece:
            return False
    return True


def require_content(fields):
    """Check stored shape and scheduler limits before comparing two copies."""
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
        if remaining < 0 or not _canonical(data):
            raise ValueError("Invalid scheduled attachment data")
