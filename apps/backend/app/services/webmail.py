from app.services.mail_auth import hosted as hosted_auth
import imaplib
from app.services.mail_inbox import hosted as hosted_inbox, reader, sync
from app.services.mail_compose import hosted, markup
from app.services import webmail_draft_lock
from app.services.mail_drafts import DraftService, mime
import logging
import smtplib as smtplib
import ssl
from email.message import EmailMessage

import redis

from app.core.config import settings
from app.core.security import decrypt_secret, encrypt_secret, hash_token
from app.services.engine_router import execute_binary, execute_mail_render_plan, execute_mail_structured_profile
from app.services.engine_runtime import MimeScan as MimeScan
from app.services.metrics import MAIL_MIME_SCAN_BYTES, MAIL_MIME_SCAN_TOTAL
from app.services.mailbox_events import publish_mailbox_change


logger = logging.getLogger(__name__)


WebmailError = markup.WebmailError

def _redis():
    return redis.Redis.from_url(settings.redis_url, decode_responses=True)


def _auth_service():
    return hosted_auth.HostedSessions(
        close_imap=_close_imap,
        imap=_imap,
        redis=_redis,
        call_authenticate=authenticate,
        decrypt_secret=decrypt_secret,
        encrypt_secret=encrypt_secret,
        hash_token=hash_token,
        settings=settings,
    )


def _session_key(token: str) -> str:
    return _auth_service()._session_key(token)


def _transport_key(address: str) -> str:
    return _auth_service()._transport_key(address)


def _mail_transport(address: str) -> dict:
    return _auth_service()._mail_transport(address)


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
    return _auth_service().authenticate(address, password, imap_host=imap_host, imap_port=imap_port)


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
    return _auth_service().create_session(address, password, remember_me=remember_me, imap_host=imap_host, imap_port=imap_port, smtp_host=smtp_host, smtp_port=smtp_port)


def session_credentials(token: str) -> tuple[str, str]:
    return _auth_service().session_credentials(token)


def delete_session(token: str) -> None:
    return _auth_service().delete_session(token)


def display_name(address: str) -> str:
    return _auth_service().display_name(address)


def save_display_name(address: str, value: str) -> dict:
    return _auth_service().save_display_name(address, value)


def sender_header(address: str) -> str:
    return _auth_service().sender_header(address)


_decode = reader._decode
_decode_payload = reader._decode_payload
_part_text = reader._part_text
INCOMING_HTML_TAGS = reader.INCOMING_HTML_TAGS
INCOMING_HTML_ATTRS = reader.INCOMING_HTML_ATTRS
_visible_markup = reader._visible_markup
_html_text = reader._html_text
_message_timestamp = reader._message_timestamp
_MailStyles = reader._MailStyles
_small_mail_image = reader._small_mail_image
_mail_images = reader._mail_images
_mobile_attribute = reader._mobile_attribute
_html_body = reader._html_body
_conversation_segments = reader._conversation_segments
_plain_body = reader._plain_body
_normalized_thread_subject = reader._normalized_thread_subject
_message_id_tokens = reader._message_id_tokens
_thread_metadata = reader._thread_metadata

_renderer = reader.Renderer(
    execute_binary=lambda *args, **kwargs: execute_binary(*args, **kwargs),
    execute_mail_render_plan=lambda *args, **kwargs: execute_mail_render_plan(*args, **kwargs),
    execute_mail_structured_profile=lambda *args, **kwargs: execute_mail_structured_profile(*args, **kwargs),
    scan_total=MAIL_MIME_SCAN_TOTAL,
    scan_bytes=MAIL_MIME_SCAN_BYTES,
)

_render_contract = _renderer._render_contract
_attachments = _renderer._attachments
_message_json = _renderer._message_json

_select = hosted_inbox._select
_fetch_raw = hosted_inbox._fetch_raw
_ensure_folder = hosted_inbox._ensure_folder
_conversation_headers = hosted_inbox._conversation_headers

_peek_page = sync._peek_page
_live_inbox_page = sync.PageSync(lambda *args: _peek_page(*args))._live_inbox_page


def _mailbox_totals(client):
    from app.services.webmail_polish import mailbox_totals
    return mailbox_totals(client)


_mailbox = hosted_inbox.HostedMailbox(
    imap=lambda *args, **kwargs: _imap(*args, **kwargs),
    close_imap=lambda *args, **kwargs: _close_imap(*args, **kwargs),
    select=lambda *args, **kwargs: _select(*args, **kwargs),
    fetch_raw=lambda *args, **kwargs: _fetch_raw(*args, **kwargs),
    ensure_folder=lambda *args, **kwargs: _ensure_folder(*args, **kwargs),
    message_json=lambda *args, **kwargs: _message_json(*args, **kwargs),
    peek_page=lambda *args, **kwargs: _peek_page(*args, **kwargs),
    live_inbox_page=lambda *args, **kwargs: _live_inbox_page(*args, **kwargs),
    publish_mailbox_change=lambda *args, **kwargs: publish_mailbox_change(*args, **kwargs),
    mailbox_totals=_mailbox_totals,
)

folders = _mailbox.folders
conversation_messages = _mailbox.conversation_messages
messages = _mailbox.messages
_summary_row = _mailbox._summary_row
_read_page = _mailbox._read_page
messages_with_bodies = _mailbox.messages_with_bodies
message = _mailbox.message
set_flags = _mailbox.set_flags
move_message = _mailbox.move_message
delete_message = _mailbox.delete_message
attachment = _mailbox.attachment


def _sanitize_draft(html):
    from app.services.webmail_polish import sanitize_html
    return sanitize_html(html)


_drafts = DraftService(
    error=WebmailError,
    imap=lambda *args, **kwargs: _imap(*args, **kwargs),
    select=lambda *args, **kwargs: _select(*args, **kwargs),
    ensure_folder=lambda *args, **kwargs: _ensure_folder(*args, **kwargs),
    fetch_raw=lambda *args, **kwargs: _fetch_raw(*args, **kwargs),
    close_imap=lambda *args, **kwargs: _close_imap(*args, **kwargs),
    redis=lambda *args, **kwargs: _redis(*args, **kwargs),
    draft_replacement_lock=lambda *args, **kwargs: webmail_draft_lock.draft_replacement_lock(*args, **kwargs),
    sanitize_html=_sanitize_draft,
    sender_header=lambda *args, **kwargs: sender_header(*args, **kwargs),
    publish_mailbox_change=lambda *args, **kwargs: publish_mailbox_change(*args, **kwargs),
)
restore_draft = _drafts.restore_draft
retire_sent_draft = _drafts.retire_sent_draft
save_draft = _drafts.save_draft
_save_draft = _drafts._save_draft
_editable_draft = mime._editable_draft
_draft_pdf = mime._draft_pdf
_draft_invoice_metadata = mime._draft_invoice_metadata
_read_draft_invoice = mime._read_draft_invoice


def _append_sent(client: imaplib.IMAP4, address: str, message: EmailMessage) -> None:
    from app.services.mail_events import publish_mail_event

    hosted.append_sent(publish_mail_event, client, address, message)


send_message = hosted.PlainSender(
    timeout=lambda: settings.webmail_transport_timeout_seconds,
    sender_header=lambda *args, **kw: sender_header(*args, **kw),
    tls_context=lambda *args, **kw: _tls_context(*args, **kw),
    imap=lambda *args, **kw: _imap(*args, **kw),
    ensure_folder=lambda *args, **kw: _ensure_folder(*args, **kw),
    append_sent=lambda *args, **kw: _append_sent(*args, **kw),
    mail_transport=lambda *args, **kw: _mail_transport(*args, **kw),
    close_imap=lambda *args, **kw: _close_imap(*args, **kw),
).send_message
