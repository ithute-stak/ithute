"""Compose formatting, inline image validation and MIME attachments."""

import base64
import html
import re
from re import sub
from email.message import EmailMessage
from email.utils import make_msgid

from ..sanitizer import clean_html


from ..errors import WebmailError as WebmailError


def _visible_markup(value: str) -> str:
    # Stripping just the tags leaves CSS and script source in the message.
    # The HTML parser still enforces the allowlist on the resulting HTML.
    return sub(r"(?is)<(style|script|title)\b[^>]*>.*?(?:</\1\s*>|\Z)", "", value)


def _small_mail_image(data: bytes, kind: str) -> bool:
    # Check dimensions before sending compressed image bytes to the browser.
    if kind == "image/png" and data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"):
        width = int.from_bytes(data[16:20], "big")
        height = int.from_bytes(data[20:24], "big")
        if b"acTL" in data:
            return False
    elif kind == "image/jpeg" and data.startswith(b"\xff\xd8"):
        pos = 2
        while pos + 9 <= len(data) and data[pos] == 255:
            marker = data[pos + 1]
            length = int.from_bytes(data[pos + 2 : pos + 4], "big")
            if length < 2 or pos + 2 + length > len(data):
                return False
            if marker in (192, 193, 194) and length >= 8:
                height = int.from_bytes(data[pos + 5 : pos + 7], "big")
                width = int.from_bytes(data[pos + 7 : pos + 9], "big")
                break
            pos += 2 + length
        else:
            return False
    else:
        return False
    return 0 < width <= 2048 and 0 < height <= 2048 and width * height <= 2_000_000


ALLOWED_TAGS = [
    "p",
    "br",
    "strong",
    "b",
    "em",
    "i",
    "u",
    "ul",
    "ol",
    "li",
    "blockquote",
    "a",
    "code",
    "pre",
]
ALLOWED_ATTRS = {"a": ["href", "title"]}
SIGNATURE_ALLOWED_TAGS = [*ALLOWED_TAGS, "img"]
IMAGE_DATA_RE = re.compile(
    r"^data:image/(png|jpeg|gif|webp);base64,([A-Za-z0-9+/=\r\n]+)$", re.IGNORECASE
)
IMAGE_SRC_RE = re.compile(
    r'src="(data:image/(png|jpeg|gif|webp);base64,[A-Za-z0-9+/=]+)"', re.IGNORECASE
)
MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024


class ComposeStyles:
    """Literal mail typography only. Never allow external resources or layout CSS."""

    choices = {
        "font-family": {
            "arial",
            "georgia",
            "calibri",
            "verdana",
            "times new roman",
            "courier new",
            "tahoma",
        },
        "font-size": {
            "small",
            "medium",
            "large",
            "x-large",
            "xx-large",
            "13px",
            "16px",
            "18px",
            "24px",
            "32px",
        },
        "font-weight": {"normal", "bold", "600", "700"},
        "font-style": {"normal", "italic"},
        "text-align": {"left", "center", "right", "justify"},
        "text-decoration": {
            "underline",
            "line-through",
            "underline line-through",
            "none",
        },
    }

    @classmethod
    def sanitize_css(cls, style: str) -> str:
        safe = {}
        for rule in style[:2048].lower().split(";"):
            key, _, raw = rule.partition(":")
            key, raw = key.strip(), raw.strip()
            if key == "text-decoration-line":
                key = "text-decoration"
            if key == "font-family":
                raw = raw.strip("\"'")
            if raw in cls.choices.get(key, ()):
                safe[key] = raw
            elif key in ("color", "background-color"):
                rgb = re.fullmatch(
                    r"rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)", raw
                )
                if rgb and all(int(channel) <= 255 for channel in rgb.groups()):
                    raw = "#" + "".join(
                        f"{int(channel):02x}" for channel in rgb.groups()
                    )
                if re.fullmatch(r"#[0-9a-f]{3}(?:[0-9a-f]{3})?", raw):
                    safe[key] = raw
        return ";".join(f"{key}:{value}" for key, value in safe.items())


def _picture_size(src: str) -> int:
    match = IMAGE_DATA_RE.fullmatch(src)
    if not match or len(src) > 683_000:
        return 0
    kind = match[1].lower()
    try:
        data = base64.b64decode(match[2], validate=True)
        if len(data) > 512_000 or not _small_mail_image(data, "image/" + kind):
            return 0
        if kind == "png" and not data.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82"):
            return 0
        if kind == "jpeg" and not data.endswith(b"\xff\xd9"):
            return 0
        return len(data)
    except (ValueError, TypeError):
        return 0


def sanitize_html(value: str) -> str:
    count = total = 0

    def allowed(tag, key, val):
        nonlocal count, total
        if tag == "img":
            if key == "alt":
                return len(val) <= 240
            if key == "width":
                return bool(re.fullmatch(r"[1-9][0-9]{0,2}", val))
            if key != "src" or not val.startswith("data:image/"):
                return False
            size = _picture_size(val)
            if not size:
                raise WebmailError("Invalid inline picture")
            count += 1
            total += size
            if count > 8 or total > 1_400_000:
                raise WebmailError("Too many inline pictures")
            return True
        if tag == "a" and key == "href":
            return bool(re.match(r"^(?:https?://|mailto:)", val, re.I))
        return key == "style" or key in ALLOWED_ATTRS.get(tag, ())

    cleaned = clean_html(
        _visible_markup(value or ""),
        tags=[
            *ALLOWED_TAGS,
            "div",
            "span",
            "h1",
            "h2",
            "h3",
            "s",
            "strike",
            "hr",
            "sub",
            "sup",
            "img",
        ],
        attributes={**ALLOWED_ATTRS, "*": ["style"], "img": ["src", "alt", "width"]},
        allowed=allowed,
        css=ComposeStyles(),
        image_schemes={"data"},
    )
    return re.sub(
        r"<img\b[^>]*>", lambda m: m[0] if ' src="data:image/' in m[0] else "", cleaned
    )


def _valid_image_data_url(value: str) -> bool:
    match = IMAGE_DATA_RE.fullmatch((value or "").strip())
    if not match:
        return False
    try:
        payload = base64.b64decode(re.sub(r"\s+", "", match.group(2)), validate=True)
    except (ValueError, TypeError):
        return False
    return 0 < len(payload) <= 2 * 1024 * 1024


def _signature_attr_filter(tag: str, name: str, value: str) -> bool:
    if tag == "a":
        return name in {"href", "title"}
    if tag == "img":
        if name == "src":
            return _valid_image_data_url(value)
        return name in {"alt", "width", "height"}
    return False


def sanitize_signature_html(value: str) -> str:
    return clean_html(
        value or "",
        tags=SIGNATURE_ALLOWED_TAGS,
        attributes={**ALLOWED_ATTRS, "img": ["src", "alt", "width", "height"]},
        allowed=_signature_attr_filter,
        image_schemes={"data"},
    )


def _embedded_signature_images(value: str) -> tuple[str, list[tuple[bytes, str, str]]]:
    embedded: list[tuple[bytes, str, str]] = []

    def replace(match: re.Match[str]) -> str:
        data_url = match.group(1)
        if not _valid_image_data_url(data_url):
            return match.group(0)
        subtype = match.group(2).lower()
        encoded = data_url.split(",", 1)[1]
        try:
            payload = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError):
            return match.group(0)
        cid = make_msgid(domain="ithute-mail.local")
        embedded.append((payload, subtype, cid))
        return f'src="cid:{cid[1:-1]}"'

    return IMAGE_SRC_RE.sub(replace, value or ""), embedded


def add_picture_body(msg: EmailMessage, markup: str, signature_html: str = "") -> int:
    # Leave data URLs in editable drafts. Only SMTP copies use related MIME parts.
    content, pictures = _embedded_signature_images(markup)
    signature, logos = _embedded_signature_images(signature_html)
    content = content.replace("<img ", '<img style="max-width:100%;height:auto" ')
    msg.add_alternative(content + signature, subtype="html")
    part = msg.get_payload()[-1]
    for payload, subtype, cid in pictures + logos:
        part.add_related(
            payload, maintype="image", subtype=subtype, cid=cid, disposition="inline"
        )
    return len(logos)


def _attachment_payloads(
    attachments: list[dict] | None,
) -> list[tuple[bytes, str, str, str]]:
    rows: list[tuple[bytes, str, str, str]] = []
    total_bytes = 0
    for item in attachments or []:
        try:
            payload = base64.b64decode(str(item.get("content_b64", "")), validate=True)
        except Exception as exc:
            raise WebmailError("Attachment data is invalid") from exc
        total_bytes += len(payload)
        if total_bytes > MAX_ATTACHMENT_BYTES:
            raise WebmailError("Total attachment size exceeds 15 MB")
        content_type = (
            str(item.get("content_type") or "application/octet-stream")
            .split(";", 1)[0]
            .strip()
            .lower()
        )
        maintype, separator, subtype = content_type.partition("/")
        if not separator or not maintype or not subtype:
            maintype, subtype = "application", "octet-stream"
        filename = (
            str(item.get("filename") or "attachment")
            .replace("/", "_")
            .replace("\\", "_")
            .strip()[:255]
            or "attachment"
        )
        rows.append((payload, maintype, subtype, filename))
    return rows


def _plain_signature(value: str) -> str:
    if not value:
        return ""
    without_images = re.sub(r"<img\b[^>]*>", "", value, flags=re.IGNORECASE)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", without_images)).split())
