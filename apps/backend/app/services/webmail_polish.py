import base64
import html
import imaplib
import json
import logging
import re
import smtplib
import ssl
from uuid import uuid4
from datetime import datetime, timezone
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import format_datetime, getaddresses, make_msgid

import bleach
import redis

from app.core.config import settings
from app.services.webmail import WebmailError, _append_sent, _small_mail_image, _visible_markup, _ensure_folder, _imap, _tls_context, sender_header

logger = logging.getLogger(__name__)

ALLOWED_TAGS = ["p", "br", "strong", "b", "em", "i", "u", "ul", "ol", "li", "blockquote", "a", "code", "pre"]
ALLOWED_ATTRS = {"a": ["href", "title"]}
SIGNATURE_ALLOWED_TAGS = [*ALLOWED_TAGS, "img"]
IMAGE_DATA_RE = re.compile(r"^data:image/(png|jpeg|gif|webp);base64,([A-Za-z0-9+/=\r\n]+)$", re.IGNORECASE)
IMAGE_SRC_RE = re.compile(r'src="(data:image/(png|jpeg|gif|webp);base64,[A-Za-z0-9+/=]+)"', re.IGNORECASE)
CONTACT_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CONTACT_SCAN_LIMIT = 100
MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024
PRESENCE_TTL_SECONDS = 90
PUBLIC_SHARED_DOMAINS = {
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com",
    "yahoo.com", "icloud.com", "me.com", "proton.me", "protonmail.com",
}


def _redis():
    return redis.Redis.from_url(settings.redis_url, decode_responses=True)


class ComposeStyles:
    """Literal mail typography only. Never allow external resources or layout CSS."""
    choices = {
        "font-family": {"arial", "georgia", "calibri", "verdana", "times new roman", "courier new", "tahoma"},
        "font-size": {"small", "medium", "large", "x-large", "xx-large", "13px", "16px", "18px", "24px", "32px"},
        "font-weight": {"normal", "bold", "600", "700"},
        "font-style": {"normal", "italic"},
        "text-align": {"left", "center", "right", "justify"},
        "text-decoration": {"underline", "line-through", "underline line-through", "none"},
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
                rgb = re.fullmatch(r"rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)", raw)
                if rgb and all(int(channel) <= 255 for channel in rgb.groups()):
                    raw = "#" + "".join(f"{int(channel):02x}" for channel in rgb.groups())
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

    cleaned = bleach.clean(
        _visible_markup(value or ""),
        tags=[*ALLOWED_TAGS, "div", "span", "h1", "h2", "h3", "s", "strike", "hr", "sub", "sup", "img"],
        attributes=allowed,
        css_sanitizer=ComposeStyles(),
        protocols=["http", "https", "mailto", "data"],
        strip=True,
    )
    return re.sub(r'<img\b[^>]*>', lambda m: m[0] if ' src="data:image/' in m[0] else '', cleaned)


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
    return bleach.clean(
        value or "",
        tags=SIGNATURE_ALLOWED_TAGS,
        attributes=_signature_attr_filter,
        protocols=["http", "https", "mailto", "data"],
        strip=True,
    )


def signature(address: str) -> str:
    try:
        return _redis().get(f"webmail:signature:{address.lower()}") or ""
    except redis.RedisError as exc:
        raise WebmailError("Webmail preferences store is unavailable") from exc


def save_signature(address: str, value: str) -> dict:
    safe = sanitize_signature_html(value)[:20000]
    try:
        _redis().set(f"webmail:signature:{address.lower()}", safe)
    except redis.RedisError as exc:
        raise WebmailError("Webmail preferences store is unavailable") from exc
    return {"saved": True, "html": safe}


def _contact_meta_key(address: str) -> str:
    return f"webmail:contacts-meta:{address.lower()}"


def _contact_domain(value: str) -> str:
    normal = _normal_contact(value)
    return normal.rsplit("@", 1)[-1] if "@" in normal else ""


def _shared_contacts_key(address: str) -> str:
    return f"webmail:shared-contacts:{_contact_domain(address)}"


def _relationship_key(kind: str, address: str, email_address: str) -> str:
    return f"webmail:relationship:{kind}:{_normal_contact(address)}:{_normal_contact(email_address)}"


def _chat_key(left: str, right: str) -> str:
    first, second = sorted([_normal_contact(left), _normal_contact(right)])
    return f"webmail:chat:{first}:{second}"


def _normal_contact(value: str) -> str:
    return (value or "").strip().lower()


def _clean_name(value: str) -> str:
    return " ".join((value or "").replace("\r", " ").replace("\n", " ").split())[:255]


def _contact_metadata(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else {}
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}


def _learn_contact(address: str, email_address: str, display_name: str = "", source: str = "automatic") -> dict | None:
    owner = _normal_contact(address)
    email_address = _normal_contact(email_address)
    if not CONTACT_RE.fullmatch(email_address) or email_address == owner:
        return None

    source = source if source in {"incoming", "outgoing", "manual"} else "automatic"
    now = datetime.now(timezone.utc).isoformat()
    name = _clean_name(display_name)
    try:
        store = _redis()
        contacts_key = f"webmail:contacts:{owner}"
        meta_key = _contact_meta_key(owner)
        existing_name = store.hget(contacts_key, email_address) or ""
        meta = _contact_metadata(store.hget(meta_key, email_address))
        sources = {str(item) for item in meta.get("sources", []) if item}
        if not sources and existing_name:
            sources.add("manual")
        sources.add(source)
        if existing_name and "manual" in sources:
            name = existing_name
        elif not name:
            name = existing_name
        store.hset(contacts_key, email_address, name)
        owner_domain = _contact_domain(owner)
        if owner_domain and owner_domain not in PUBLIC_SHARED_DOMAINS:
            store.hset(_shared_contacts_key(owner), email_address, name)
        store.hset(
            meta_key,
            email_address,
            json.dumps(
                {
                    "sources": sorted(sources),
                    "last_seen": now,
                    "interactions": int(meta.get("interactions", 0) or 0) + 1,
                    "pinned": bool(meta.get("pinned", False)),
                },
                separators=(",", ":"),
            ),
        )
    except redis.RedisError as exc:
        raise WebmailError("Webmail contacts store is unavailable") from exc
    return {"saved": True, "email": email_address, "name": name, "sources": sorted(sources), "last_seen": now}


def learn_contacts_from_headers(address: str, headers: list[str], source: str) -> int:
    learned = 0
    for display_name, email_address in getaddresses([item for item in headers if item]):
        if _learn_contact(address, email_address, display_name, source):
            learned += 1
    return learned


def _presence_key(address: str) -> str:
    return f"webmail:presence:{_normal_contact(address)}"


def touch_presence(address: str) -> None:
    try:
        _redis().setex(_presence_key(address), PRESENCE_TTL_SECONDS, datetime.now(timezone.utc).isoformat())
    except redis.RedisError:
        pass


def contact_presence(addresses: list[str]) -> dict[str, bool]:
    clean = [_normal_contact(value) for value in addresses if _normal_contact(value)]
    if not clean:
        return {}
    try:
        values = _redis().mget([_presence_key(value) for value in clean])
    except redis.RedisError:
        return {value: False for value in clean}
    return {value: bool(values[index]) for index, value in enumerate(clean)}


def _revision_key(address: str) -> str:
    return f"webmail:relationship-revision:{_normal_contact(address)}"


def relationship_changes(address: str, email: str | None, since: str) -> dict:
    """Read the revision first so a concurrent write is replayed on the next tick."""
    try:
        store = _redis()
        revision = store.get(_revision_key(address)) or "initial"
        if since == revision or not email:
            return {"revision": revision}
        meta = _contact_metadata(store.hget(_contact_meta_key(_normal_contact(address)), _normal_contact(email)))
        return {
            "revision": revision,
            "pinned": bool(meta.get("pinned")),
            "notes": relationship_notes(address, email),
            "tasks": relationship_tasks(address, email),
        }
    except redis.RedisError as exc:
        raise WebmailError("Webmail relationship store is unavailable") from exc


def set_contact_pinned(address: str, email_address: str, pinned: bool) -> dict:
    owner = _normal_contact(address)
    email_address = _normal_contact(email_address)
    if not CONTACT_RE.fullmatch(email_address):
        raise WebmailError("Invalid contact email address")
    try:
        store = _redis()
        meta_key = _contact_meta_key(owner)
        meta = _contact_metadata(store.hget(meta_key, email_address))
        meta["pinned"] = bool(pinned)
        pipe = store.pipeline()
        pipe.hset(meta_key, email_address, json.dumps(meta, separators=(",", ":")))
        pipe.set(_revision_key(owner), uuid4().hex)
        pipe.execute()
    except redis.RedisError as exc:
        raise WebmailError("Webmail contacts store is unavailable") from exc
    return {"email": email_address, "pinned": bool(pinned)}


def shared_contacts(address: str) -> list[dict]:
    owner_domain = _contact_domain(address)
    if not owner_domain or owner_domain in PUBLIC_SHARED_DOMAINS:
        return []
    try:
        raw = _redis().hgetall(_shared_contacts_key(address))
    except redis.RedisError as exc:
        raise WebmailError("Webmail contacts store is unavailable") from exc
    return [
        {"email": email_address, "name": display_name, "domain": _contact_domain(email_address)}
        for email_address, display_name in sorted(raw.items())
    ][:200]


def add_relationship_note(address: str, email_address: str, text: str) -> dict:
    clean = " ".join((text or "").replace("\r", " ").replace("\n", " ").split())[:2000]
    if not clean:
        raise WebmailError("Note cannot be empty")
    item = {"text": clean, "created_at": datetime.now(timezone.utc).isoformat()}
    try:
        store = _redis()
        key = _relationship_key("notes", address, email_address)
        pipe = store.pipeline()
        pipe.lpush(key, json.dumps(item, separators=(",", ":")))
        pipe.ltrim(key, 0, 99)
        pipe.set(_revision_key(address), uuid4().hex)
        pipe.execute()
    except redis.RedisError as exc:
        raise WebmailError("Webmail relationship store is unavailable") from exc
    return item


def relationship_notes(address: str, email_address: str) -> list[dict]:
    try:
        rows = _redis().lrange(_relationship_key("notes", address, email_address), 0, 99)
    except redis.RedisError as exc:
        raise WebmailError("Webmail relationship store is unavailable") from exc
    return [_contact_metadata(row) for row in rows if _contact_metadata(row)]


def add_relationship_task(address: str, email_address: str, text: str, due_at: str = "") -> dict:
    clean = " ".join((text or "").replace("\r", " ").replace("\n", " ").split())[:1000]
    if not clean:
        raise WebmailError("Task cannot be empty")
    now = datetime.now(timezone.utc)
    item = {
        "id": f"{int(now.timestamp() * 1000)}",
        "text": clean,
        "due_at": (due_at or "")[:64],
        "completed": False,
        "created_at": now.isoformat(),
    }
    try:
        store = _redis()
        key = _relationship_key("tasks", address, email_address)
        pipe = store.pipeline()
        pipe.lpush(key, json.dumps(item, separators=(",", ":")))
        pipe.ltrim(key, 0, 99)
        pipe.set(_revision_key(address), uuid4().hex)
        pipe.execute()
    except redis.RedisError as exc:
        raise WebmailError("Webmail relationship store is unavailable") from exc
    return item


def relationship_tasks(address: str, email_address: str) -> list[dict]:
    try:
        rows = _redis().lrange(_relationship_key("tasks", address, email_address), 0, 99)
    except redis.RedisError as exc:
        raise WebmailError("Webmail relationship store is unavailable") from exc
    return [_contact_metadata(row) for row in rows if _contact_metadata(row)]


def internal_chat_messages(address: str, peer: str) -> list[dict]:
    if _contact_domain(address) != _contact_domain(peer):
        return []
    try:
        rows = _redis().lrange(_chat_key(address, peer), -100, -1)
    except redis.RedisError as exc:
        raise WebmailError("Internal chat store is unavailable") from exc
    return [_contact_metadata(row) for row in rows if _contact_metadata(row)]


def send_internal_chat(address: str, peer: str, text: str) -> dict:
    if _contact_domain(address) != _contact_domain(peer):
        raise WebmailError("Internal chat is only available between mailboxes on the same company domain")
    clean = " ".join((text or "").replace("\r", " ").replace("\n", " ").split())[:4000]
    if not clean:
        raise WebmailError("Chat message cannot be empty")
    item = {
        "from": _normal_contact(address),
        "to": _normal_contact(peer),
        "text": clean,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        store = _redis()
        key = _chat_key(address, peer)
        store.rpush(key, json.dumps(item, separators=(",", ":")))
        store.ltrim(key, -100, -1)
    except redis.RedisError as exc:
        raise WebmailError("Internal chat store is unavailable") from exc
    return item


def contacts(address: str, query: str = "") -> list[dict]:
    owner = address.lower()
    try:
        store = _redis()
        raw = store.hgetall(f"webmail:contacts:{owner}")
        meta_raw = store.hgetall(_contact_meta_key(owner))
    except redis.RedisError as exc:
        raise WebmailError("Webmail contacts store is unavailable") from exc
    q = query.strip().lower()
    rows = []
    for email_address, display_name in raw.items():
        if q and q not in email_address.lower() and q not in display_name.lower():
            continue
        meta = _contact_metadata(meta_raw.get(email_address))
        sources = [str(item) for item in meta.get("sources", []) if item]
        if not sources:
            sources = ["manual"]
        rows.append(
            {
                "email": email_address,
                "name": display_name,
                "sources": sources,
                "last_seen": str(meta.get("last_seen") or ""),
                "interactions": int(meta.get("interactions", 0) or 0),
                "pinned": bool(meta.get("pinned", False)),
                "domain": _contact_domain(email_address),
            }
        )
    return sorted(rows, key=lambda row: (row["last_seen"], row["name"].lower(), row["email"].lower()), reverse=True)[:100]


def save_contact(address: str, email_address: str, display_name: str = "") -> dict:
    result = _learn_contact(address, email_address, display_name, "manual")
    if not result:
        raise WebmailError("Invalid contact email address")
    return result


def _scan_contact_folder(client: imaplib.IMAP4, address: str, folder: str, source: str) -> None:
    status, _ = client.select(folder, readonly=True)
    if status != "OK":
        return
    status, data = client.uid("search", None, "ALL")
    if status != "OK" or not data or not data[0]:
        return
    uids = data[0].decode(errors="replace").split()[-CONTACT_SCAN_LIMIT:]
    if not uids:
        return
    status, fetched = client.uid("fetch", ",".join(uids), "(BODY.PEEK[HEADER.FIELDS (FROM REPLY-TO TO CC)])")
    if status != "OK" or not fetched:
        return
    for part in fetched:
        if not isinstance(part, tuple) or len(part) != 2 or not part[1]:
            continue
        try:
            parsed = BytesParser(policy=policy.default).parsebytes(part[1])
        except Exception:
            continue
        if source == "outgoing":
            headers = [str(parsed.get("To") or ""), str(parsed.get("Cc") or "")]
        else:
            headers = [str(parsed.get("From") or ""), str(parsed.get("Reply-To") or "")]
        try:
            learn_contacts_from_headers(address, headers, source)
        except WebmailError:
            return


def mailbox_totals(client) -> list[dict]:
    status, data = client.list()
    if status != "OK":
        raise WebmailError("Unable to list mailbox folders")
    rows = []
    for item in data or []:
        text = item.decode(errors="replace") if isinstance(item, bytes) else str(item)
        name = text.rsplit(" ", 1)[-1].strip('"')
        s, result = client.status(name, "(MESSAGES UNSEEN)")
        values = (result[0].decode(errors="replace") if s == "OK" and result and result[0] else "")
        m = re.search(r"MESSAGES\s+(\d+).*UNSEEN\s+(\d+)", values)
        rows.append({"name": name, "messages": int(m.group(1)) if m else 0, "unseen": int(m.group(2)) if m else 0})
    return rows


def folder_counts(address: str, password: str, *, discover_contacts: bool = True) -> list[dict]:
    client = _imap(address, password)
    try:
        rows = mailbox_totals(client)
        if not discover_contacts:
            return rows

        # Contact discovery is intentionally best-effort. It scans recent Inbox
        # and Sent headers using the already-authenticated IMAP session, so
        # normal mailbox refreshes continuously grow compose autocomplete.
        try:
            inbox_name = next((row["name"] for row in rows if row["name"].lower() == "inbox"), "INBOX")
            sent_name = next((row["name"] for row in rows if "sent" in row["name"].lower()), "")
            _scan_contact_folder(client, address, inbox_name, "incoming")
            if sent_name:
                _scan_contact_folder(client, address, sent_name, "outgoing")
        except Exception:
            pass
        return rows
    finally:
        try:
            client.logout()
        except Exception:
            pass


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
    content = content.replace('<img ', '<img style="max-width:100%;height:auto" ')
    msg.add_alternative(content + signature, subtype="html")
    part = msg.get_payload()[-1]
    for payload, subtype, cid in pictures + logos:
        part.add_related(payload, maintype="image", subtype=subtype, cid=cid, disposition="inline")
    return len(logos)


def _attachment_payloads(attachments: list[dict] | None) -> list[tuple[bytes, str, str, str]]:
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
        content_type = str(item.get("content_type") or "application/octet-stream").split(";", 1)[0].strip().lower()
        maintype, separator, subtype = content_type.partition("/")
        if not separator or not maintype or not subtype:
            maintype, subtype = "application", "octet-stream"
        filename = str(item.get("filename") or "attachment").replace("/", "_").replace("\\", "_").strip()[:255] or "attachment"
        rows.append((payload, maintype, subtype, filename))
    return rows


def _plain_signature(value: str) -> str:
    if not value:
        return ""
    without_images = re.sub(r"<img\b[^>]*>", "", value, flags=re.IGNORECASE)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", without_images)).split())


def send_rich_message(
    address: str,
    password: str,
    to: list[str],
    cc: list[str],
    bcc: list[str],
    subject: str,
    body_text: str,
    body_html: str,
    signature_html: str = "",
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

    safe_html = sanitize_html(body_html)
    safe_signature = sanitize_signature_html(signature_html or signature(address))
    plain_body = body_text or re.sub(r"<[^>]+>", " ", body_html or "")
    plain_sig = _plain_signature(safe_signature)
    plain = html.unescape(plain_body)
    if plain_sig:
        plain = f"{plain.rstrip()}\n\n{plain_sig}" if plain.strip() else plain_sig
    msg.set_content(plain)

    logo_count = 0
    if safe_html or safe_signature:
        logo_count = add_picture_body(msg, safe_html or f"<p>{html.escape(body_text)}</p>", safe_signature)

    attachment_rows = _attachment_payloads(attachments)
    for payload, maintype, subtype, filename in attachment_rows:
        msg.add_attachment(payload, maintype=maintype, subtype=subtype, filename=filename)

    recipients = [*to, *cc, *bcc]
    try:
        with smtplib.SMTP(settings.webmail_smtp_host, settings.webmail_smtp_port, timeout=settings.webmail_transport_timeout_seconds) as smtp:
            smtp.ehlo()
            smtp.starttls(context=_tls_context())
            smtp.ehlo()
            smtp.login(address, password)
            smtp.send_message(msg, from_addr=address, to_addrs=recipients)
    except (smtplib.SMTPException, OSError, ssl.SSLError) as exc:
        raise WebmailError("Unable to send rich message") from exc

    try:
        client = _imap(address, password)
        try:
            _ensure_folder(client, "Sent")
            _append_sent(client, address, msg)
        finally:
            client.logout()
    except Exception:
        # A post-delivery failure must never requeue an accepted message.
        logger.warning("Sent copy or notification unavailable after SMTP delivery")

    # Learn successful outgoing recipients immediately. A Redis preference-store
    # outage must never make a message that was already sent look unsuccessful.
    try:
        learn_contacts_from_headers(address, [*to, *cc, *bcc], "outgoing")
    except WebmailError:
        pass

    return {
        "sent": True,
        "message_id": msg["Message-ID"],
        "recipients": len(recipients),
        "attachments": len(attachment_rows),
        "html": bool(safe_html or safe_signature),
        "signature_images": logo_count,
    }
