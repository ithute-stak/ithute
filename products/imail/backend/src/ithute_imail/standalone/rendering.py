"""Local rendering using the same Python fallbacks as the integrated runtime."""

import hashlib
import logging
from dataclasses import dataclass
from types import SimpleNamespace

from ..inbox.reader import Renderer


@dataclass(frozen=True)
class MimeScan:
    bytes: int
    header_bytes: int
    body_bytes: int
    lines: int
    crlf_lines: int
    non_ascii: int
    nul_bytes: int
    boundary_markers: int
    attachment_signals: int


@dataclass(frozen=True)
class BlobProfile:
    bytes: int
    nul_bytes: int
    control_bytes: int
    high_bytes: int
    fnv1a64: int


def python_mime_scan(data: bytes) -> MimeScan:
    split_at = data.find(b"\r\n\r\n")
    separator = 4
    if split_at < 0:
        split_at = data.find(b"\n\n")
        separator = 2
    header_bytes = len(data) if split_at < 0 else split_at + separator
    lower = data.lower()
    attachment_signals = int(
        b"content-disposition" in lower or b"filename" in lower or b"name" in lower
    )
    return MimeScan(
        bytes=len(data),
        header_bytes=header_bytes,
        body_bytes=max(0, len(data) - header_bytes),
        lines=0 if not data else data.count(b"\n") + 1,
        crlf_lines=data.count(b"\r\n"),
        non_ascii=sum(1 for value in data if value >= 128),
        nul_bytes=data.count(b"\x00"),
        boundary_markers=sum(
            1 for line in data.split(b"\n") if line.lstrip(b"\r").startswith(b"--")
        ),
        attachment_signals=attachment_signals,
    )


def _python_fnv1a64(data: bytes) -> int:
    value = 14695981039346656037
    for byte in data:
        value ^= byte
        value = value * 1099511628211 & 18446744073709551615
    return value


def python_blob_profile(data: bytes) -> BlobProfile:
    return BlobProfile(
        bytes=len(data),
        nul_bytes=data.count(b"\x00"),
        control_bytes=sum(
            1 for value in data if value < 32 and value not in {9, 10, 13}
        ),
        high_bytes=sum(1 for value in data if value >= 128),
        fnv1a64=_python_fnv1a64(data),
    )


def plan(metrics: dict):
    payload = {
        "has_html": bool(metrics.get("has_html")),
        "characters": max(0, int(metrics.get("characters") or 0)),
        "lines": max(0, int(metrics.get("lines") or 0)),
        "longest_line": max(0, int(metrics.get("longest_line") or 0)),
        "table_count": max(0, int(metrics.get("table_count") or 0)),
        "link_count": max(0, int(metrics.get("link_count") or 0)),
        "attachment_count": max(0, int(metrics.get("attachment_count") or 0)),
    }
    fallback = {
        "engine": "python-fallback",
        "layout": "transactional"
        if payload["table_count"]
        else "longform_plain"
        if not payload["has_html"] and payload["longest_line"] > 220
        else "document",
        "reader_width": "wide" if payload["table_count"] else "comfortable",
        "horizontal_fit": "scroll_tables" if payload["table_count"] else "wrap",
        "density": "compact"
        if payload["characters"] < 800
        else "long"
        if payload["characters"] > 6000
        else "comfortable",
        "collapse_quotes": payload["characters"] > 12000,
    }
    return result(fallback)


def profile(metrics: dict):
    form = {
        "has_html": str(bool(metrics.get("has_html"))).lower(),
        "table_count": str(max(0, int(metrics.get("table_count") or 0))),
        "link_count": str(max(0, int(metrics.get("link_count") or 0))),
        "attachment_count": str(max(0, int(metrics.get("attachment_count") or 0))),
        "characters": str(max(0, int(metrics.get("characters") or 0))),
        "heading_count": str(max(0, int(metrics.get("heading_count") or 0))),
        "quote_count": str(max(0, int(metrics.get("quote_count") or 0))),
    }
    fallback = {
        "engine": "python-fallback",
        "semantic_type": "transactional"
        if int(form["table_count"])
        else "longform_plain"
        if form["has_html"] == "false" and int(form["characters"]) > 6000
        else "message",
        "collapse_quoted_history": int(form["quote_count"]) >= 3
        or int(form["characters"]) > 12000,
        "preserve_semantic_tables": int(form["table_count"]) > 0,
        "prefer_readable_width": int(form["table_count"]) == 0,
        "standards_profile": "email-content-v1",
    }
    return result(fallback)


def result(value):
    return SimpleNamespace(engine="python", value=value)


def execute(operation, data):
    return result(
        {
            "mail.mime_scan": python_mime_scan,
            "native.blob_profile": python_blob_profile,
            "mail.sha256": lambda b: hashlib.sha256(b).hexdigest(),
        }[operation](data)
    )


class ScanLog:
    def labels(self, *labels):
        logger = logging.getLogger(__name__)
        return SimpleNamespace(
            inc=lambda: logger.debug("scan %s", labels),
            observe=lambda size: logger.debug("bytes %s %d", labels, size),
        )


renderer = Renderer(execute, plan, profile, ScanLog(), ScanLog())
