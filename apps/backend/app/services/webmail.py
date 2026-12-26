import base64
import imaplib
import json
import logging
import secrets
import smtplib
import ssl
from datetime import datetime, timezone
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import format_datetime, formataddr, make_msgid, parsedate_to_datetime
from html import unescape
from re import sub

import bleach
import redis

from app.core.config import settings
from app.core.security import decrypt_secret, encrypt_secret, hash_token
from app.services.engine_router import execute_binary, execute_mail_render_plan, execute_mail_structured_profile
from app.services.engine_runtime import MimeScan
from app.services.metrics import MAIL_MIME_SCAN_BYTES, MAIL_MIME_SCAN_TOTAL
from app.services.mailbox_events import publish_mailbox_change


logger = logging.getLogger(__name__)


class WebmailError(RuntimeError):
    pass


def _redis():
    return redis.Redis.from_url(settings.redis_url, decode_responses=True)


def _session_key(token: str) -> str:
    return f"webmail:session:{hash_token(token)}"


def _transport_key(address: str) -> str:
    return f"webmail:transport:{address.strip().lower()}"


def _mail_transport(address: str) -> dict:
    defaults = {
        "imap_host": settings.webmail_imap_host,
        "imap_port": settings.webmail_imap_port,
        "smtp_host": settings.webmail_smtp_host,
        "smtp_port": settings.webmail_smtp_port,
    }
    try:
        raw = _redis().get(_transport_key(address))
    except redis.RedisError:
        return defaults
    if not raw:
        return defaults
    try:
        payload = json.loads(raw)
        imap_port = int(payload.get("imap_port") or defaults["imap_port"])
        smtp_port = int(payload.get("smtp_port") or defaults["smtp_port"])
        return {
            "imap_host": str(payload.get("imap_host") or defaults["imap_host"]),
            "imap_port": imap_port if 1 <= imap_port <= 65535 else defaults["imap_port"],
            "smtp_host": str(payload.get("smtp_host") or defaults["smtp_host"]),
            "smtp_port": smtp_port if 1 <= smtp_port <= 65535 else defaults["smtp_port"],
        }
    except (TypeError, ValueError, json.JSONDecodeError):
        return defaults


def _tls_context() -> ssl.SSLContext:
    """Build the TLS policy used by hosted webmail transports.

    Production connects to the public mail hostname and must verify its
    certificate. Development keeps the historical relaxed mode so local
    self-signed mail containers remain usable.
    """
    context = ssl.create_default_context()
    if settings.environment.lower() != "production":
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    return context


def _close_imap(client: imaplib.IMAP4) -> None:
    try:
        client.logout()
    except Exception:
        pass


def _connect_imap(host: str | None = None, port: int | None = None) -> imaplib.IMAP4:
    """Open IMAP with the transport expected by the configured port.

    Port 993 is implicit TLS (IMAPS). Other configured IMAP ports use
    STARTTLS, including the standard submission-style port 143 setup used by
    local development. Treat handshake/greeting failures as transport errors,
    not bad passwords.
    """
    try:
        resolved_host = host or settings.webmail_imap_host
        resolved_port = port or settings.webmail_imap_port
        if resolved_port == 993:
            return imaplib.IMAP4_SSL(
                resolved_host,
                resolved_port,
                ssl_context=_tls_context(),
                timeout=settings.webmail_transport_timeout_seconds,
            )

        client = imaplib.IMAP4(
            resolved_host,
            resolved_port,
            timeout=settings.webmail_transport_timeout_seconds,
        )
        client.starttls(ssl_context=_tls_context())
        return client
    except (imaplib.IMAP4.error, OSError, ssl.SSLError) as exc:
        raise WebmailError("Mail server connection failed") from exc


def _imap(address: str, password: str, host: str | None = None, port: int | None = None) -> imaplib.IMAP4:
    transport = _mail_transport(address)
    client = _connect_imap(host or transport["imap_host"], port or transport["imap_port"])
    try:
        client.login(address, password)
        return client
    except imaplib.IMAP4.error as exc:
        _close_imap(client)
        raise WebmailError("Mailbox address or password was not accepted") from exc
    except (OSError, ssl.SSLError) as exc:
        _close_imap(client)
        raise WebmailError("Mail server connection failed") from exc


def authenticate(address: str, password: str, *, imap_host: str | None = None, imap_port: int | None = None) -> None:
    client = _imap(address, password, imap_host, imap_port)
    try:
        client.noop()
    finally:
        _close_imap(client)


def create_session(
    address: str,
    password: str,
    *,
    remember_me: bool = False,
    imap_host: str | None = None,
    imap_port: int | None = None,
    smtp_host: str | None = None,
    smtp_port: int | None = None,
) -> str:
    authenticate(address, password, imap_host=imap_host, imap_port=imap_port)
    ttl = max(settings.webmail_session_ttl_seconds, 30 * 86400) if remember_me else settings.webmail_session_ttl_seconds
    token = secrets.token_urlsafe(48)
    payload = json.dumps(
        {
            "address": address.strip().lower(),
            "password": encrypt_secret(password),
            "created_at": datetime.now(timezone.utc).isoformat(),
        },
        separators=(",", ":"),
    )
    try:
        store = _redis()
        store.setex(_session_key(token), ttl, payload)
        if imap_host or smtp_host:
            transport = {
                "imap_host": imap_host or settings.webmail_imap_host,
                "imap_port": imap_port or settings.webmail_imap_port,
                "smtp_host": smtp_host or settings.webmail_smtp_host,
                "smtp_port": smtp_port or settings.webmail_smtp_port,
            }
            store.setex(
                _transport_key(address),
                max(ttl, store.ttl(_transport_key(address))),
                json.dumps(transport, separators=(",", ":")),
            )
    except redis.RedisError as exc:
        raise WebmailError("Webmail session store is unavailable") from exc
    return token


def session_credentials(token: str) -> tuple[str, str]:
    if not token:
        raise WebmailError("Webmail session is missing")
    try:
        raw = _redis().get(_session_key(token))
    except redis.RedisError as exc:
        raise WebmailError("Webmail session store is unavailable") from exc
    if not raw:
        raise WebmailError("Webmail session expired")
    try:
        payload = json.loads(raw)
        address = str(payload["address"])
        password = decrypt_secret(str(payload["password"]))
    except (KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:
        raise WebmailError("Webmail session is invalid") from exc
    return address, password


def delete_session(token: str) -> None:
    if not token:
        return
    try:
        _redis().delete(_session_key(token))
    except redis.RedisError as exc:
        raise WebmailError("Webmail session store is unavailable") from exc


def display_name(address: str) -> str:
    try:
        return (_redis().get(f"webmail:display-name:{address.lower()}") or "").strip()
    except redis.RedisError as exc:
        raise WebmailError("Webmail preferences store is unavailable") from exc


def save_display_name(address: str, value: str) -> dict:
    clean = " ".join((value or "").replace("\r", " ").replace("\n", " ").split())[:255]
    key = f"webmail:display-name:{address.lower()}"
    try:
        if clean:
            _redis().set(key, clean)
        else:
            _redis().delete(key)
    except redis.RedisError as exc:
        raise WebmailError("Webmail preferences store is unavailable") from exc
    return {"saved": True, "display_name": clean}


def sender_header(address: str) -> str:
    name = display_name(address)
    return formataddr((name, address)) if name else address


def _decode(value) -> str:
    if value is None:
        return ""
    return str(value)


def _decode_payload(value, charset: str | None = None) -> str:
    """Return MIME content as text even when the email package returns bytes.

    Non-text root parts such as application/octet-stream legitimately return
    bytes from EmailMessage.get_content(). A mailbox list must still be able to
    produce a safe snippet instead of raising TypeError while joining bytes.
    """
    if value is None:
        return ""
    if not isinstance(value, bytes):
        return str(value)

    encoding = charset or "utf-8"
    try:
        return value.decode(encoding, errors="replace")
    except (LookupError, UnicodeError):
        return value.decode("utf-8", errors="replace")


def _part_text(part) -> str:
    try:
        value = part.get_content()
    except Exception:
        value = part.get_payload(decode=True) or b""
    return _decode_payload(value, part.get_content_charset())


INCOMING_HTML_TAGS = [
    "p", "br", "div", "span", "strong", "b", "em", "i", "u", "s",
    "ul", "ol", "li", "blockquote", "a", "code", "pre", "hr",
    "h1", "h2", "h3", "h4", "h5", "h6",
    "table", "thead", "tbody", "tfoot", "tr", "th", "td",
]
INCOMING_HTML_ATTRS = {
    "a": ["href", "title"],
    "table": ["role"],
    "th": ["colspan", "rowspan", "scope"],
    "td": ["colspan", "rowspan"],
}


def _visible_markup(value: str) -> str:
    # Stripping just the tags leaves CSS and script source in the message.
    # Bleach still enforces the allowlist on the resulting HTML.
    return sub(r"(?is)<(style|script|title)\b[^>]*>.*?(?:</\1\s*>|\Z)", "", value)


def _html_text(value: str) -> str:
    value = sub(r"(?i)<(?:br\b[^>]*|/(?:p|div|li|tr|h[1-6]|blockquote))>", "\n", _visible_markup(value))
    return unescape(sub(r"<[^>]+>", " ", value))


def _message_timestamp(value) -> int | None:
    try:
        date = parsedate_to_datetime(str(value))
        return int((date if date.tzinfo else date.replace(tzinfo=timezone.utc)).timestamp())
    except (ValueError, TypeError, OverflowError, OSError, IndexError):
        return None


class _MailStyles:
    # Only allow literal values. Never pass through URLs, selectors or variables.
    @staticmethod
    def sanitize_css(style: str) -> str:
        import re

        allowed = {
            "text-align": {"left", "right", "center", "justify"},
            "font-weight": {"bold", "600", "700", "800", "900"},
            "font-style": {"italic"},
            "text-decoration": {"underline", "line-through"},
        }
        output = {}
        for item in style[:2048].lower().split(";"):
            key, _, value = item.partition(":")
            key, value = key.strip(), value.strip()
            if value in allowed.get(key, ()):
                output[key] = value
            elif key in ("color", "background-color") and re.fullmatch(r"#[0-9a-f]{3}(?:[0-9a-f]{3})?", value):
                output[key] = value
        return ";".join(f"{key}:{value}" for key, value in output.items())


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
            length = int.from_bytes(data[pos + 2:pos + 4], "big")
            if length < 2 or pos + 2 + length > len(data):
                return False
            if marker in (192, 193, 194) and length >= 8:
                height = int.from_bytes(data[pos + 5:pos + 7], "big")
                width = int.from_bytes(data[pos + 7:pos + 9], "big")
                break
            pos += 2 + length
        else:
            return False
    else:
        return False
    return 0 < width <= 2048 and 0 < height <= 2048 and width * height <= 2_000_000


def _mail_images(message, markup: str) -> dict:
    import re

    wanted = set(re.findall(r'<img\b[^>]*\bsrc="cid:([a-zA-Z0-9._@+-]{1,180})"', markup))
    images = {}
    remaining = 1_500_000
    if not wanted:
        return images
    for part in message.walk():
        cid = str(part.get("Content-ID", "")).strip().strip("<>")
        if cid not in wanted or cid in images or part.get_content_disposition() == "attachment":
            continue
        kind = part.get_content_type()
        if kind not in ("image/png", "image/jpeg"):
            continue
        data = part.get_payload(decode=True) or b""
        if len(data) <= min(remaining, 512_000) and _small_mail_image(data, kind):
            images[cid] = base64.b64encode(data).decode("ascii")
            remaining -= len(data)
            if len(images) >= 8:
                break
    return images


def _mobile_attribute(tag, name, value):
    import re

    if tag == "img":
        return (name == "width" and bool(re.fullmatch(r"[1-9][0-9]{0,2}", value))) or (name == "alt" and len(value) <= 240) or (
            name == "src" and bool(re.fullmatch(r"cid:[a-zA-Z0-9._@+-]{1,180}", value))
        )
    return name == "style" or name in INCOMING_HTML_ATTRS.get(tag, ())


def _html_body(message, *, rich_mobile=False) -> str:
    parts = message.walk() if message.is_multipart() else [message]
    for part in parts:
        if part.get_content_type() != "text/html" or part.get_content_disposition() == "attachment":
            continue
        raw_html = _part_text(part)
        if not raw_html:
            continue
        # Incoming HTML is never trusted as a web page. Strip scripts, style,
        # forms, remote media and layout-control attributes. The frontend owns
        # typography, width and spacing so wildly different newsletters,
        # receipts and security messages render consistently.
        return bleach.clean(
            _visible_markup(raw_html),
            tags=INCOMING_HTML_TAGS + (["img", "caption", "sup", "sub"] if rich_mobile else []),
            attributes=_mobile_attribute if rich_mobile else INCOMING_HTML_ATTRS,
            css_sanitizer=_MailStyles() if rich_mobile else None,
            protocols=["http", "https", "mailto"] + (["cid"] if rich_mobile else []),
            strip=True,
            strip_comments=True,
        )[:1_000_000]
    return ""


def _conversation_segments(body_text: str, body_html: str) -> dict:
    text = body_text.replace("\r\n", "\n").replace("\r", "\n")
    main_text = text
    quoted_text = ""
    signature_text = ""
    footer_text = ""

    quote_markers = (
        "\n-----Original Message-----",
        "\n---------- Forwarded message ----------",
        "\nOn ",
    )
    quote_positions = [pos for marker in quote_markers if (pos := text.find(marker)) >= 0]
    gt_lines = [idx for idx, line in enumerate(text.split("\n")) if line.lstrip().startswith(">")]
    if gt_lines:
        lines = text.split("\n")
        char_pos = sum(len(line) + 1 for line in lines[:gt_lines[0]])
        quote_positions.append(char_pos)
    if quote_positions:
        split_at = min(quote_positions)
        main_text = text[:split_at].rstrip()
        quoted_text = text[split_at:].strip()

    signature_markers = ("\n-- \n", "\nSent from my iPhone", "\nSent from my Android", "\nGet Outlook for ")
    sig_positions = [pos for marker in signature_markers if (pos := main_text.find(marker)) >= 0]
    if sig_positions:
        split_at = min(sig_positions)
        signature_text = main_text[split_at:].strip()
        main_text = main_text[:split_at].rstrip()

    lower_main = main_text.lower()
    footer_markers = ("unsubscribe", "privacy policy", "manage preferences", "confidentiality notice")
    footer_candidates = [lower_main.rfind(marker) for marker in footer_markers if lower_main.rfind(marker) >= max(0, len(lower_main) - 1800)]
    if footer_candidates:
        split_at = min(footer_candidates)
        line_start = main_text.rfind("\n", 0, split_at)
        if line_start >= 0 and len(main_text) - line_start <= 2200:
            footer_text = main_text[line_start:].strip()
            main_text = main_text[:line_start].rstrip()

    main_html = body_html
    quoted_html = ""
    if body_html:
        lower_html = body_html.lower()
        blockquote_at = lower_html.find("<blockquote")
        if blockquote_at >= 0:
            main_html = body_html[:blockquote_at].rstrip()
            quoted_html = body_html[blockquote_at:].strip()

    return {
        "main_text": main_text,
        "quoted_text": quoted_text,
        "signature_text": signature_text,
        "footer_text": footer_text,
        "main_html": main_html,
        "quoted_html": quoted_html,
        "has_quoted_history": bool(quoted_text or quoted_html),
        "has_signature": bool(signature_text),
        "has_footer": bool(footer_text),
    }


def _render_contract(body_text: str, body_html: str, attachments: list[dict], scan: MimeScan, scan_engine: str, raw: bytes) -> dict:
    normalized_text = body_text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized_text.split("\n") if normalized_text else []
    longest_line = max((len(line) for line in lines), default=0)
    html_lower = body_html.lower()
    link_count = html_lower.count("<a ") + normalized_text.lower().count("http://") + normalized_text.lower().count("https://")
    table_count = html_lower.count("<table")
    heading_count = sum(html_lower.count(f"<h{level}") for level in range(1, 7))
    quote_count = html_lower.count("<blockquote") + sum(1 for line in lines if line.lstrip().startswith(">"))
    segments = _conversation_segments(body_text, body_html)
    cpp_profile = execute_binary("native.blob_profile", normalized_text.encode("utf-8", errors="replace"))
    metrics = {
        "has_html": bool(body_html),
        "characters": len(normalized_text),
        "lines": len(lines),
        "longest_line": longest_line,
        "table_count": table_count,
        "heading_count": heading_count,
        "quote_count": quote_count,
        "link_count": link_count,
        "attachment_count": len(attachments),
    }
    go_plan = execute_mail_render_plan(metrics)
    java_profile = execute_mail_structured_profile(metrics)
    if body_html:
        kind = "structured_html"
    elif longest_line > 220 or (lines and len(lines) <= 3 and len(normalized_text) > 800):
        kind = "longform_plain"
    else:
        kind = "plain"
    if table_count:
        kind = "transactional_table"
    layout = str(go_plan.value.get("layout") or "")
    if layout == "transactional":
        kind = "transactional_table"
    elif layout == "longform_plain":
        kind = "longform_plain"
    density = str(go_plan.value.get("density") or ("compact" if len(normalized_text) < 800 else "comfortable" if len(normalized_text) < 6000 else "long"))
    return {
        "version": 1,
        "kind": kind,
        "density": density,
        "has_html": bool(body_html),
        "has_plain": bool(body_text.strip()),
        "character_count": len(normalized_text),
        "line_count": len(lines),
        "longest_line": longest_line,
        "table_count": table_count,
        "heading_count": heading_count,
        "quote_count": quote_count,
        "link_count": link_count,
        "attachment_count": len(attachments),
        "engines": {
            "mime_structure": scan_engine,
            "text_shape": cpp_profile.engine,
            "layout_plan": go_plan.engine,
            "structured_profile": java_profile.engine,
            "orchestrator": "python",
        },
        "safe_html_policy": "semantic-tags-no-style-no-script-no-form-no-remote-media",
        "conversation": {
            "has_quoted_history": segments["has_quoted_history"],
            "has_signature": segments["has_signature"],
            "has_footer": segments["has_footer"],
            "collapse_quoted_history": bool(java_profile.value.get("collapse_quoted_history")) or segments["has_quoted_history"],
            "main_text": segments["main_text"],
            "quoted_text": segments["quoted_text"],
            "signature_text": segments["signature_text"],
            "footer_text": segments["footer_text"],
            "main_html": segments["main_html"],
            "quoted_html": segments["quoted_html"],
        },
        "layout_plan": go_plan.value,
        "structured_profile": java_profile.value,
    }


def _plain_body(message) -> str:
    if message.is_multipart():
        for part in message.walk():
            if part.get_content_type() == "text/plain" and part.get_content_disposition() != "attachment":
                return _part_text(part)
        for part in message.walk():
            if part.get_content_type() == "text/html" and part.get_content_disposition() != "attachment":
                html = _part_text(part)
                return _html_text(html)
        return ""

    value = _part_text(message)
    if message.get_content_type() == "text/html":
        value = _html_text(value)
    return value


def _attachments(message, scan: MimeScan | None = None) -> list[dict]:
    # The Rust/Python pre-scan is deliberately conservative. A zero signal
    # means there is no filename/name/Content-Disposition marker anywhere in
    # the raw RFC822 bytes, so the authoritative Python MIME tree cannot expose
    # an attachment through the fields this function uses.
    if scan is not None and scan.attachment_signals == 0:
        return []

    rows = []
    attachment_index = 0
    for part in message.walk():
        filename = part.get_filename()
        disposition = part.get_content_disposition()
        if filename or disposition == "attachment":
            payload = part.get_payload(decode=True) or b""
            digest = execute_binary("mail.sha256", payload)
            profile = execute_binary("native.blob_profile", payload)
            rows.append(
                {
                    "index": attachment_index,
                    "filename": filename or f"attachment-{attachment_index + 1}",
                    "content_type": part.get_content_type(),
                    "size": len(payload),
                    "sha256": digest.value,
                    "fingerprint": str(profile.value.fnv1a64),
                    "nul_bytes": profile.value.nul_bytes,
                    "control_bytes": profile.value.control_bytes,
                    "high_bytes": profile.value.high_bytes,
                    "profile_engine": profile.engine,
                }
            )
            attachment_index += 1
    return rows


def _normalized_thread_subject(value: str) -> str:
    text = " ".join(str(value or "").split()).strip().lower()
    previous = None
    while text and text != previous:
        previous = text
        text = sub(r"^(?:(?:re|fw|fwd)\s*:\s*)+", "", text, flags=0).strip()
        text = sub(r"^\[(?:external|ext|spam|bulk)\]\s*", "", text, flags=0).strip()
    return text[:255]


def _message_id_tokens(value: str) -> list[str]:
    raw = str(value or "")
    tokens = []
    for match in __import__("re").findall(r"<[^>]{1,500}>", raw):
        normalized = match.strip().lower()
        if normalized not in tokens:
            tokens.append(normalized)
    return tokens[:100]


def _thread_metadata(parsed) -> dict:
    message_id = _decode(parsed.get("Message-ID"))
    in_reply_to = _decode(parsed.get("In-Reply-To"))
    references = _decode(parsed.get("References"))
    subject = _decode(parsed.get("Subject")) or "(no subject)"
    return {
        "message_id_tokens": _message_id_tokens(message_id),
        "in_reply_to_tokens": _message_id_tokens(in_reply_to),
        "reference_tokens": _message_id_tokens(references),
        "subject_key": _normalized_thread_subject(subject),
    }


def _message_json(uid: str, raw: bytes, meta: bytes | str = b"", include_body: bool = False, *, rich_mobile=False) -> dict:
    scan_execution = execute_binary("mail.mime_scan", raw)
    scan = scan_execution.value
    scan_engine = scan_execution.engine
    parsed = BytesParser(policy=policy.default).parsebytes(raw)
    meta_text = meta.decode(errors="replace") if isinstance(meta, bytes) else str(meta)
    body = _plain_body(parsed)
    normalized = " ".join(body.split())
    attachment_walk = "skipped" if scan.attachment_signals == 0 else "walked"
    MAIL_MIME_SCAN_TOTAL.labels(scan_engine, attachment_walk).inc()
    MAIL_MIME_SCAN_BYTES.labels(scan_engine).observe(scan.bytes)
    if scan.nul_bytes:
        logger.debug(
            "Webmail MIME pre-scan detected NUL bytes uid=%s engine=%s count=%s",
            uid,
            scan_engine,
            scan.nul_bytes,
        )
    attachments = _attachments(parsed, scan)
    safe_html = _html_body(parsed, rich_mobile=rich_mobile) if include_body else ""
    thread = _thread_metadata(parsed)
    row = {
        "uid": uid,
        "message_id": _decode(parsed.get("Message-ID")),
        "thread": thread,
        "in_reply_to": _decode(parsed.get("In-Reply-To")),
        "references": _decode(parsed.get("References")),
        "from": _decode(parsed.get("From")),
        "to": _decode(parsed.get("To")),
        "cc": _decode(parsed.get("Cc")),
        "reply_to": _decode(parsed.get("Reply-To")),
        "return_path": _decode(parsed.get("Return-Path")),
        "authentication_results": _decode(parsed.get("Authentication-Results")),
        "received_spf": _decode(parsed.get("Received-SPF")),
        "dkim_signature_present": bool(parsed.get("DKIM-Signature")),
        "subject": _decode(parsed.get("Subject")) or "(no subject)",
        "date": _decode(parsed.get("Date")),
        "date_unix": _message_timestamp(parsed.get("Date")),
        "seen": "\\Seen" in meta_text,
        "flagged": "\\Flagged" in meta_text,
        "answered": "\\Answered" in meta_text,
        "draft": "\\Draft" in meta_text,
        "snippet": normalized[:240],
        "attachments": attachments,
    }
    if include_body:
        row["body_text"] = body
        row["body_html"] = safe_html
        if safe_html or (not rich_mobile and parsed.get_body(preferencelist=("html",)) is not None):
            from app.services.mail_quote import compose_quote

            markup = safe_html if rich_mobile else _html_body(parsed, rich_mobile=True)
            pictures = _mail_images(parsed, markup)
            row["quote_html"] = compose_quote(markup, pictures)
            if rich_mobile:
                row["inline_images"] = pictures
        elif rich_mobile:
            row["inline_images"] = {}
        row["render_contract"] = _render_contract(body, safe_html, attachments, scan, scan_engine, raw)
    return row


def _select(client: imaplib.IMAP4, folder: str, readonly: bool = False) -> None:
    status, _ = client.select(folder, readonly=readonly)
    if status != "OK":
        raise WebmailError("Unable to open mailbox folder")


def _fetch_raw(client: imaplib.IMAP4, uid: str, mark_seen: bool = False) -> tuple[bytes, bytes | str]:
    query = "(RFC822 FLAGS)" if mark_seen else "(BODY.PEEK[] FLAGS)"
    status, fetched = client.uid("fetch", uid, query)
    if status != "OK" or not fetched:
        raise WebmailError("Message was not found")
    pair = next((part for part in fetched if isinstance(part, tuple) and len(part) == 2), None)
    if not pair:
        raise WebmailError("Message was not found")
    return pair[1], pair[0]


def _ensure_folder(client: imaplib.IMAP4, folder: str) -> None:
    status, _ = client.status(folder, "(MESSAGES)")
    if status == "OK":
        return
    status, _ = client.create(folder)
    if status != "OK":
        raise WebmailError(f"Unable to create mailbox folder {folder}")


def folders(address: str, password: str) -> list[dict]:
    client = _imap(address, password)
    try:
        status, data = client.list()
        if status != "OK":
            raise WebmailError("Unable to list mailbox folders")
        rows = []
        for item in data or []:
            text = item.decode(errors="replace") if isinstance(item, bytes) else str(item)
            name = text.rsplit(" ", 1)[-1].strip('"')
            rows.append({"name": name, "raw": text})
        preferred = {"INBOX": 0, "Drafts": 1, "Sent": 2, "Junk": 3, "Spam": 3, "Trash": 4, "Archive": 5}
        rows.sort(key=lambda x: (preferred.get(x["name"], 10), x["name"].lower()))
        return rows
    finally:
        _close_imap(client)


def _conversation_headers(client, folder: str, ids: list[str]) -> list[dict]:
    import re

    if not ids:
        return []
    fields = "(UID BODY.PEEK[HEADER.FIELDS (MESSAGE-ID IN-REPLY-TO REFERENCES FROM DATE SUBJECT)])"
    status, data = client.uid("fetch", ",".join(ids), fields)
    if status != "OK":
        raise WebmailError("Unable to load conversation headers")
    items = []
    for pair in data or []:
        if not isinstance(pair, tuple) or len(pair) != 2:
            continue
        match = re.search(rb"\bUID (\d+)\b", pair[0])
        if not match or match[1].decode() not in ids:
            continue
        parsed = BytesParser(policy=policy.default).parsebytes(pair[1], headersonly=True)
        items.append({
            "uid": match[1].decode(), "folder": folder, "thread": _thread_metadata(parsed),
            "from": _decode(parsed.get("From")), "date": _decode(parsed.get("Date")),
            "date_unix": _message_timestamp(parsed.get("Date")),
            "subject": _decode(parsed.get("Subject")),
        })
    return items


def conversation_messages(address: str, password: str, folder: str, uid: str) -> dict:
    """Bound mailbox work and leave unread flags intact, including for the seed."""
    import re

    if folder not in {"INBOX", "Sent"} or not re.fullmatch(r"[1-9][0-9]{0,9}", uid):
        raise ValueError("Invalid conversation selection")
    client = _imap(address, password)
    try:
        _select(client, folder, readonly=True)
        seed = _conversation_headers(client, folder, [uid])
        if not seed:
            raise WebmailError("Message was not found")
        thread = seed[0]["thread"]
        candidates = (thread["message_id_tokens"][:1] + thread["reference_tokens"][:1]
                      + thread["in_reply_to_tokens"][:1] + thread["reference_tokens"][-1:])
        def valid_key(key):
            return re.fullmatch(r'<[!-~]{1,498}>', key) and not any(c in key for c in '"\\')

        keys = [key for key in dict.fromkeys(candidates) if valid_key(key)]
        if not keys:
            return {"items": [], "partial": bool(candidates)}
        # IMAP SEARCH HEADER uses substring matching. Recheck entire tokens below.
        items = []
        partial = False
        seen = {(folder, uid)}
        searched = set()
        for depth in range(3):
            parents = []
            searched.update(keys)
            criteria = [f'HEADER {field} "{key}"' for key in keys
                        for field in ("Message-ID", "In-Reply-To", "References")]
            search = "OR " * (len(criteria) - 1) + " ".join(criteria)
            for target in (folder, "Sent" if folder == "INBOX" else "INBOX"):
                if depth or target != folder:
                    try:
                        _select(client, target, readonly=True)
                    except WebmailError:
                        partial = True
                        continue
                status, data = client.uid("search", None, "UNDELETED", search)
                if status != "OK":
                    raise WebmailError("Unable to search conversation")
                ids = [v.decode() for v in (data[0] or b"").split() if v.isdigit()] if data else []
                if len(ids) > 50:
                    partial = True
                    ids = ids[:25] + ids[-25:]
                ids = [v for v in ids if (target, v) not in seen]
                seen.update((target, v) for v in ids)
                matches = _conversation_headers(client, target, ids)
                partial |= len(matches) != len(ids)
                for row in matches:
                    if target == folder and row["uid"] == uid:
                        continue
                    if any(set(keys).intersection(row["thread"][name]) for name in
                           ("message_id_tokens", "in_reply_to_tokens", "reference_tokens")):
                        items.append(row)
                        parents.extend(row["thread"]["reference_tokens"][:1])
                        parents.extend(row["thread"]["in_reply_to_tokens"][:1])
            pending = [key for key in dict.fromkeys(parents) if key not in searched and valid_key(key)]
            if not pending:
                break
            partial |= len(pending) > 4 or depth == 2
            keys = pending[:4]
        return {"items": items, "partial": partial}
    finally:
        _close_imap(client)


def _peek_page(client, selected):
    """Bound literals to 64 KiB per UID. Fall back for large or missing messages."""
    import re

    try:
        status, parts = client.uid("fetch", ",".join(selected), "(UID FLAGS BODY.PEEK[]<0.65536>)")
    except imaplib.IMAP4.error:
        return {}
    result = {}
    if status == "OK":
        for part in parts or []:
            if not isinstance(part, tuple) or len(part) != 2:
                continue
            meta, raw = part
            match = re.search(rb"\bUID (\d+)\b", meta)
            if match and b"FLAGS (" in meta and len(raw) < 65536:
                uid = match[1].decode()
                if uid in selected:
                    result[uid] = raw, meta
    return result


def _live_inbox_page(client, uids, counts, offset, limit, *, continuous=False):
    """Catch up on the selected connection before decoding any message bodies."""
    import time

    def search(key):
        status, data = client.uid("search", None, key)
        if status != "OK" or not data or data[0] is None:
            raise WebmailError("Unable to verify inbox snapshot")
        return data[0].decode("ascii").split()

    inbox = next((row for row in counts if row["name"].upper() == "INBOX"), None)
    if inbox is None:
        raise WebmailError("Inbox totals unavailable")
    batch = {}
    moving = inbox["messages"] != len(uids)
    # During a burst, poll membership instead of downloading a moving page
    # on every attempt. Share one short settling budget across all retries.
    deadline = time.monotonic() + (0 if continuous else 1.35)
    for attempt in range(4):
        if moving:
            for _ in range(12):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(min(0.12, remaining))
                latest = search("ALL")[::-1]
                if latest == uids:
                    break
                uids = latest
        selected = uids[offset : offset + limit]
        batch = {uid: batch[uid] for uid in selected if uid in batch}
        missing = [uid for uid in selected if uid not in batch]
        if missing:
            batch.update(_peek_page(client, missing))
        # The two ALL searches bracket the unread snapshot. Reuse immutable
        # literals on a shifted page, but take seen flags from the final search.
        unseen = set(search("UNSEEN"))
        current = search("ALL")[::-1]
        stable = current == uids
        # Descending UIDs on one selected connection: a strict suffix proves
        # every original message is still present. Freeze at the earlier UID
        # boundary if arrivals continue. The next hint covers the new prefix.
        exhausted = attempt == 3 or time.monotonic() >= deadline
        appended = (exhausted and len(current) > len(uids)
                    and current[len(current) - len(uids):] == uids)
        if (stable or appended) and unseen.issubset(current):
            if appended:
                unseen.intersection_update(uids)
            inbox.update(messages=len(uids), unseen=len(unseen))
            return uids, batch, unseen
        uids = current
        moving = True
    raise WebmailError("Inbox changed during refresh")


def messages(address: str, password: str, folder: str = "INBOX", limit: int = 50, offset: int = 0, query: str = "", *, live: bool = False) -> dict:
    client = _imap(address, password)
    try:
        return _read_page(client, folder, limit, offset, query, live)
    finally:
        _close_imap(client)


def _summary_row(uid, raw, meta, previous):
    # IMAP message bytes are immutable for a UID, but flags can change
    # independently. Compare the literal too, including after UIDVALIDITY resets.
    cached = previous.get(uid) if previous else None
    if cached is None or cached[0] != raw:
        return _message_json(uid, raw, meta)
    row = cached[1].copy()
    flags = meta.decode(errors="replace") if isinstance(meta, bytes) else str(meta)
    for name in ("Seen", "Flagged", "Answered", "Draft"):
        row[name.lower()] = "\\" + name in flags
    return row


def _read_page(client, folder, limit, offset, query, live, *, continuous=False, previous=None, folder_counts=None):
    extra = {}
    if live:
        from app.services.webmail_polish import mailbox_totals
        extra["counts"] = mailbox_totals(client) if folder_counts is None else [dict(row) for row in folder_counts]
    _select(client, folder, readonly=True)
    if query.strip():
        safe = query.strip().replace("\\", "\\\\").replace('"', '\\"')[:255]
        status, data = client.uid("search", None, "TEXT", f'"{safe}"')
    else:
        status, data = client.uid("search", None, "ALL")
    if status != "OK":
        raise WebmailError("Unable to search mailbox")
    uids = data[0].decode(errors="replace").split() if data and data[0] else []
    uids.reverse()
    unseen = None
    if live and folder.upper() == "INBOX" and not query.strip():
        uids, batch, unseen = _live_inbox_page(client, uids, extra["counts"], offset, limit, continuous=continuous)
    else:
        batch = _peek_page(client, uids[offset : offset + limit]) if live and limit > 1 and offset < len(uids) else {}
    selected = uids[offset : offset + limit]
    rows = []
    skipped = 0
    retained = {}
    for uid in selected:
        try:
            raw, meta = batch.get(uid) or _fetch_raw(client, uid, mark_seen=False)
            row = _summary_row(uid, raw, meta, previous)
            if previous is not None and len(raw) <= 16384:
                retained[uid] = (raw, row)
            if unseen is not None:
                row["seen"] = uid not in unseen
            rows.append(row)
        except Exception as exc:
            skipped += 1
            logger.warning("Skipping unreadable webmail message folder=%s uid=%s: %s", folder, uid, exc)
    if previous is not None:
        previous.clear()
        previous.update(retained)
    return {
        **extra,
        "items": rows,
        "total": len(uids),
        "folder": folder,
        "limit": limit,
        "offset": offset,
        "query": query.strip(),
        "skipped": skipped,
    }


def messages_with_bodies(
    address: str,
    password: str,
    folder: str = "INBOX",
    limit: int = 20,
    offset: int = 0,
    query: str = "",
) -> dict:
    """Fetch a bounded page of full messages over one IMAP session.

    This is intended for intelligence/scanning workloads. It uses BODY.PEEK so
    analysis never marks a message as read merely because a model inspected it.
    """
    client = _imap(address, password)
    try:
        _select(client, folder, readonly=True)
        if query.strip():
            safe = query.strip().replace("\\", "\\\\").replace('"', '\\"')[:255]
            status, data = client.uid("search", None, "TEXT", f'"{safe}"')
        else:
            status, data = client.uid("search", None, "ALL")
        if status != "OK":
            raise WebmailError("Unable to search mailbox")

        uids = data[0].decode(errors="replace").split() if data and data[0] else []
        uids.reverse()
        selected = uids[offset : offset + limit]
        rows = []
        skipped = 0
        for uid in selected:
            try:
                raw, meta = _fetch_raw(client, uid, mark_seen=False)
                rows.append(_message_json(uid, raw, meta, include_body=True))
            except Exception as exc:
                skipped += 1
                logger.warning(
                    "Skipping unreadable intelligence message folder=%s uid=%s: %s",
                    folder,
                    uid,
                    exc,
                )
        return {
            "items": rows,
            "total": len(uids),
            "folder": folder,
            "limit": limit,
            "offset": offset,
            "query": query.strip(),
            "skipped": skipped,
        }
    finally:
        _close_imap(client)


def message(address: str, password: str, uid: str, folder: str = "INBOX", *, rich_mobile=False) -> dict:
    client = _imap(address, password)
    try:
        _select(client, folder, readonly=False)
        raw, meta = _fetch_raw(client, uid, mark_seen=True)
        try:
            return _message_json(uid, raw, meta, include_body=True, rich_mobile=rich_mobile)
        except Exception as exc:
            logger.warning("Unable to parse webmail message folder=%s uid=%s: %s", folder, uid, exc)
            raise WebmailError("Unable to read message") from exc
    finally:
        _close_imap(client)


def set_flags(address: str, password: str, uid: str, folder: str, seen: bool | None = None, flagged: bool | None = None, answered: bool | None = None) -> dict:
    client = _imap(address, password)
    try:
        _select(client, folder, readonly=False)
        changes = (("\\Seen", seen), ("\\Flagged", flagged), ("\\Answered", answered))
        for flag, value in changes:
            if value is None:
                continue
            operation = "+FLAGS.SILENT" if value else "-FLAGS.SILENT"
            status, _ = client.uid("store", uid, operation, f"({flag})")
            if status != "OK":
                raise WebmailError("Unable to update message flags")
        raw, meta = _fetch_raw(client, uid, mark_seen=False)
        publish_mailbox_change(address, "flags_changed")
        try:
            return _message_json(uid, raw, meta)
        except Exception as exc:
            logger.warning("Unable to parse webmail message after flag update folder=%s uid=%s: %s", folder, uid, exc)
            raise WebmailError("Unable to read message") from exc
    finally:
        _close_imap(client)


def move_message(address: str, password: str, uid: str, folder: str, destination: str) -> dict:
    if folder == destination:
        raise WebmailError("Source and destination folders are the same")
    client = _imap(address, password)
    try:
        _select(client, folder, readonly=False)
        _ensure_folder(client, destination)
        status, _ = client.uid("copy", uid, destination)
        if status != "OK":
            raise WebmailError("Unable to copy message to destination folder")
        status, _ = client.uid("store", uid, "+FLAGS.SILENT", "(\\Deleted)")
        if status != "OK":
            raise WebmailError("Unable to remove source message")
        client.expunge()
        publish_mailbox_change(address, "message_moved")
        return {"moved": True, "uid": uid, "from": folder, "to": destination}
    finally:
        _close_imap(client)


def delete_message(address: str, password: str, uid: str, folder: str) -> dict:
    if folder.lower() not in {"trash", "deleted", "deleted items"}:
        return move_message(address, password, uid, folder, "Trash")
    client = _imap(address, password)
    try:
        _select(client, folder, readonly=False)
        status, _ = client.uid("store", uid, "+FLAGS.SILENT", "(\\Deleted)")
        if status != "OK":
            raise WebmailError("Unable to delete message")
        client.expunge()
        publish_mailbox_change(address, "message_deleted")
        return {"deleted": True, "uid": uid, "folder": folder}
    finally:
        _close_imap(client)


def restore_draft(address: str, password: str, uid: int, message_id: str) -> dict:
    from app.services.webmail_draft_identity import DraftVersion, verify_active_draft

    client = _imap(address, password)
    try:
        _select(client, "Drafts", readonly=True)
        from app.services.webmail_draft_identity import require_uidplus
        require_uidplus(client)
        _, values = client.response("UIDVALIDITY")
        if not values or not isinstance(values[0], bytes) or not values[0].isdigit():
            raise ValueError("Missing folder generation")
        revision = DraftVersion(int(values[0]), uid)
        verify_active_draft(client, revision)
        raw, _ = _fetch_raw(client, str(uid), mark_seen=False)
        from app.services.webmail_polish import sanitize_html
        draft = _editable_draft(raw, message_id)
        draft["body_html"] = sanitize_html(draft["body_html"])
        return {**draft, "uid": uid, "uidvalidity": revision.uidvalidity}
    finally:
        _close_imap(client)


def _draft_invoice_metadata(part, item):
    # Fold the opaque ticket into short words in Drafts only. Outbound MIME
    # is rebuilt from the PDF bytes and never includes these private fields.
    token = item.get("invoice_ticket")
    if token:
        part["X-iMail-Invoice"] = " ".join(token[i:i+60] for i in range(0, len(token), 60))
        if item.get("invoice_id"):
            part["X-iMail-Document"] = str(item["invoice_id"])
            part["X-iMail-Revision"] = str(item["invoice_revision"])


def _read_draft_invoice(part):
    token = "".join(str(part.get("X-iMail-Invoice", "")).split())
    if not token:
        return {}
    metadata = {"invoice_ticket": token}
    if part.get("X-iMail-Document"):
        metadata.update(invoice_id=str(part["X-iMail-Document"]), invoice_revision=int(part["X-iMail-Revision"]))
    return metadata


def _draft_pdf(filename: str, payload: bytes, declared: str) -> bool:
    """Recognize PDF drafts, including older generic parts, without trusting a suffix alone."""
    kind = declared.partition(";")[0].strip().lower()
    candidate = kind == "application/pdf" or (
        kind in ("", "application/octet-stream") and filename.lower().endswith(".pdf")
    )
    return candidate and payload.startswith(b"%PDF-") and b"%%EOF" in payload[-1024:]


def _editable_draft(raw: bytes, message_id: str) -> dict:
    """Accept only MIME parts the composer can reproduce without dropping content."""
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    if not message_id or _decode(msg.get("Message-ID")) != message_id:
        raise ValueError("The selected draft changed")
    result = {"subject": str(msg.get("Subject", "")), "attachments": []}
    for field in ("to", "cc", "bcc"):
        recipients = []
        for header in msg.get_all(field, []):
            if header.defects:
                raise ValueError("Invalid draft recipients")
            recipients.extend(item.addr_spec for item in header.addresses)
        result[field] = recipients
    total = 0
    for part in msg.walk():
        kind = part.get_content_type()
        if part.defects:
            raise ValueError("Malformed draft")
        if kind in ("multipart/mixed", "multipart/alternative") and part.is_multipart():
            continue
        if part.is_multipart() or part.get_content_disposition() == "inline":
            raise ValueError("Unsupported embedded content")
        if part.get_content_disposition() == "attachment":
            name = part.get_filename()
            data = part.get_payload(decode=True)
            total += len(data or b"")
            if (not name or len(name) > 255 or not data or part.defects or
                    len(result["attachments"]) >= 20 or total > 15 * 1024 * 1024):
                raise ValueError("Unsupported attachment")
            result["attachments"].append({
                **_read_draft_invoice(part),
                **({"content_type": "application/pdf"} if _draft_pdf(name, data, kind) else {}),
                "filename": name, "content_b64": base64.b64encode(data).decode("ascii"),
            })
            continue
        key = {"text/plain": "body_text", "text/html": "body_html"}.get(kind)
        if not key or key in result or part.get_filename():
            raise ValueError("Unsupported draft part")
        try:
            content = part.get_content(errors="strict")
        except LookupError as exc:
            raise ValueError("Invalid character encoding") from exc
        if part.defects:
            raise ValueError("Invalid body")
        normalized = content.replace("\r\n", "\n")
        result[key] = normalized if key == "body_text" and msg.get("X-iMail-Trailing-Newline") == "yes" else normalized.removesuffix("\n")
    if "body_text" not in result:
        raise ValueError("Missing text alternative")
    result.setdefault("body_html", "")
    return result


def retire_sent_draft(address: str, password: str, uidvalidity: int, uid: int) -> bool:
    """Cleanup after SMTP success must never turn into a send retry."""
    from app.services.webmail_draft_identity import DraftVersion, retire_verified_draft
    from app.services.webmail_draft_lock import draft_replacement_lock

    try:
        version = DraftVersion(uidvalidity, uid)
        with draft_replacement_lock(_redis(), address, uidvalidity, uid) as lock:
            client = _imap(address, password)
            try:
                _select(client, "Drafts")
                lock.extend(300, replace_ttl=True)
                retired = retire_verified_draft(client, version)
                if retired:
                    try:
                        publish_mailbox_change(address, "changed")
                    except Exception:
                        logger.warning("Sent draft removed but notification failed")
                return retired
            finally:
                _close_imap(client)
    except Exception:
        return False


def save_draft(address: str, password: str, to: list[str], cc: list[str], subject: str, body_text: str, *, bcc: list[str] | None = None, body_html: str = "", attachments: list[dict] | None = None, previous_version: tuple[int, int] | None = None) -> dict:
    if previous_version is None:
        return _save_draft(address, password, to, cc, subject, body_text,
                           bcc=bcc, body_html=body_html, attachments=attachments)
    from app.services.webmail_draft_identity import DraftVersion
    from app.services.webmail_draft_lock import draft_replacement_lock, DraftLockUnavailable
    try:
        version = DraftVersion(*previous_version)
        with draft_replacement_lock(_redis(), address, version.uidvalidity, version.uid) as lock:
            return _save_draft(address, password, to, cc, subject, body_text,
                               bcc=bcc, body_html=body_html, attachments=attachments,
                               previous_version=previous_version, replacement_lock=lock)
    except (DraftLockUnavailable, ValueError) as exc:
        raise WebmailError(str(exc)) from exc


def _save_draft(address: str, password: str, to: list[str], cc: list[str], subject: str, body_text: str, *, bcc: list[str] | None = None, body_html: str = "", attachments: list[dict] | None = None, previous_version: tuple[int, int] | None = None, replacement_lock=None) -> dict:
    msg = EmailMessage()
    msg["From"] = sender_header(address)
    if to:
        msg["To"] = ", ".join(to)
    if cc:
        msg["Cc"] = ", ".join(cc)
    if bcc:
        msg["Bcc"] = ", ".join(bcc)
    msg["Subject"] = subject
    msg["Date"] = format_datetime(datetime.now(timezone.utc))
    msg["Message-ID"] = make_msgid(domain=address.split("@", 1)[-1])
    if body_text.endswith("\n"):
        msg["X-iMail-Trailing-Newline"] = "yes"
    msg.set_content(body_text)
    if body_html:
        msg.add_alternative(body_html, subtype="html")
    total = 0
    for item in attachments or []:
        try:
            payload = base64.b64decode(str(item.get("content_b64", "")), validate=True)
        except (ValueError, TypeError) as exc:
            raise WebmailError("Attachment data is invalid") from exc
        total += len(payload)
        if total > 15 * 1024 * 1024:
            raise WebmailError("Total attachment size exceeds 15 MB")
        filename = str(item.get("filename") or "attachment")[:255]
        is_pdf = _draft_pdf(filename, payload, str(item.get("content_type") or ""))
        msg.add_attachment(payload, maintype="application", subtype="pdf" if is_pdf else "octet-stream",
                           filename=filename)
        _draft_invoice_metadata(msg.get_payload()[-1], item)
    client = _imap(address, password)
    try:
        from app.services.webmail_draft_identity import (
            DraftVersion, verify_replacement_target, retire_replaced_draft,
        )
        previous = DraftVersion(*previous_version) if previous_version is not None else None
        _ensure_folder(client, "Drafts")
        if previous is not None:
            _select(client, "Drafts")
            try:
                verify_replacement_target(client, previous)
            except ValueError as exc:
                raise WebmailError(str(exc)) from exc
        if replacement_lock is not None:
            try:
                replacement_lock.extend(300, replace_ttl=True)
            except redis.RedisError as exc:
                raise WebmailError("Draft replacement lock expired or unavailable") from exc
        status, _ = client.append("Drafts", "\\Draft", imaplib.Time2Internaldate(datetime.now().timestamp()), msg.as_bytes())
        if status != "OK":
            raise WebmailError("Unable to save draft")
        result = {"saved": True, "message_id": msg["Message-ID"], "folder": "Drafts"}
        # UIDPLUS is optional; legacy clients can still save without it.
        version = None
        if hasattr(client, "response"):
            _, values = client.response("APPENDUID")
            if values and isinstance(values[0], bytes):
                try:
                    version = DraftVersion.from_appenduid(values[0])
                except ValueError:
                    pass
                else:
                    result["uid"] = version.uid
                    result["uidvalidity"] = version.uidvalidity
        if previous is not None:
            result["previous_retired"] = False
            if version is not None:
                try:
                    _select(client, "Drafts")
                    if replacement_lock is not None:
                        replacement_lock.extend(300, replace_ttl=True)
                    result["previous_retired"] = retire_replaced_draft(client, previous, version)
                except (ValueError, WebmailError, imaplib.IMAP4.error, OSError, redis.RedisError):
                    # The new draft is saved; report incomplete cleanup explicitly.
                    pass
        try:
            publish_mailbox_change(address, "changed")
        except redis.RedisError:
            # Notification failure must not obscure a successful IMAP append.
            pass
        return result
    finally:
        _close_imap(client)


def attachment(address: str, password: str, uid: str, folder: str, index: int) -> tuple[str, str, bytes]:
    client = _imap(address, password)
    try:
        _select(client, folder, readonly=True)
        raw, _ = _fetch_raw(client, uid, mark_seen=False)
        parsed = BytesParser(policy=policy.default).parsebytes(raw)
        candidates = []
        for part in parsed.walk():
            if part.get_filename() or part.get_content_disposition() == "attachment":
                candidates.append(part)
        if index < 0 or index >= len(candidates):
            raise WebmailError("Attachment was not found")
        part = candidates[index]
        filename = part.get_filename() or f"attachment-{index + 1}"
        return filename, part.get_content_type(), part.get_payload(decode=True) or b""
    finally:
        _close_imap(client)


def _append_sent(client: imaplib.IMAP4, address: str, message: EmailMessage) -> None:
    """Notify all open sessions only after IMAP confirms the Sent copy."""
    status, _ = client.append(
        "Sent", "\\Seen", imaplib.Time2Internaldate(datetime.now().timestamp()), message.as_bytes()
    )
    if status != "OK":
        logger.warning("IMAP did not confirm the Sent copy after SMTP delivery")
        return

    # Both browser clients consume mailbox.changed and fetch authenticated
    # rows. Publish before logout and contact learning, without message data.
    from app.services.mail_events import publish_mail_event
    publish_mail_event(address, "mailbox.changed", {"folder": "Sent"})


def send_message(
    address: str,
    password: str,
    to: list[str],
    cc: list[str],
    bcc: list[str],
    subject: str,
    body_text: str,
    attachments: list[dict] | None = None,
    in_reply_to: str = "",
    references: str = "",
    request_read_receipt: bool = False,
) -> dict:
    msg = EmailMessage()
    msg["From"] = sender_header(address)
    msg["To"] = ", ".join(to)
    if cc:
        msg["Cc"] = ", ".join(cc)
    msg["Subject"] = subject
    msg["Date"] = format_datetime(datetime.now(timezone.utc))
    msg["Message-ID"] = make_msgid(domain=address.split("@", 1)[-1])
    if request_read_receipt:
        msg["Disposition-Notification-To"] = address
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to[:998]
    if references:
        msg["References"] = references[:4000]
    msg.set_content(body_text)

    total_attachment_bytes = 0
    for item in attachments or []:
        try:
            payload = base64.b64decode(str(item.get("content_b64", "")), validate=True)
        except Exception as exc:
            raise WebmailError("Attachment data is invalid") from exc
        total_attachment_bytes += len(payload)
        if total_attachment_bytes > 15 * 1024 * 1024:
            raise WebmailError("Total attachment size exceeds 15 MB")
        content_type = str(item.get("content_type") or "application/octet-stream")
        maintype, _, subtype = content_type.partition("/")
        if not subtype:
            maintype, subtype = "application", "octet-stream"
        filename = str(item.get("filename") or "attachment")[:255]
        msg.add_attachment(payload, maintype=maintype, subtype=subtype, filename=filename)

    recipients = [*to, *cc, *bcc]
    transport = _mail_transport(address)
    try:
        with smtplib.SMTP(transport["smtp_host"], transport["smtp_port"], timeout=settings.webmail_transport_timeout_seconds) as smtp:
            smtp.ehlo()
            smtp.starttls(context=_tls_context())
            smtp.ehlo()
            smtp.login(address, password)
            smtp.send_message(msg, from_addr=address, to_addrs=recipients)
    except (smtplib.SMTPException, OSError, ssl.SSLError) as exc:
        raise WebmailError("Unable to send message") from exc

    try:
        client = _imap(address, password)
        try:
            _ensure_folder(client, "Sent")
            _append_sent(client, address, msg)
        finally:
            _close_imap(client)
    except Exception:
        # A post-delivery failure must never requeue an accepted message.
        logger.warning("Sent copy or notification unavailable after SMTP delivery")
    return {"sent": True, "message_id": msg["Message-ID"], "recipients": len(recipients), "attachments": len(attachments or [])}
