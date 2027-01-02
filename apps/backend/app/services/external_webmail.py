from app.services.mail_auth import external as external_auth
import imaplib
from app.services.mail_inbox import providers as mailboxes
from app.services.mail_compose import providers
import smtplib as smtplib
import socket as socket
import ssl
from email.utils import formataddr

import redis

from app.core.config import settings
from app.core.security import decrypt_secret, encrypt_secret, hash_token


ExternalWebmailError = mailboxes.ExternalWebmailError

ALLOWED_IMAP_PORTS = external_auth.ALLOWED_IMAP_PORTS
ALLOWED_SMTP_PORTS = external_auth.ALLOWED_SMTP_PORTS
ALLOWED_SECURITY = external_auth.ALLOWED_SECURITY
MAX_ATTACHMENT_BYTES = external_auth.MAX_ATTACHMENT_BYTES
HOST_RE = external_auth.HOST_RE


ExternalMailboxConfig = external_auth.ExternalMailboxConfig


def _redis():
    return redis.Redis.from_url(settings.redis_url, decode_responses=True)


def _auth_service():
    return external_auth.ExternalSessions(
        call_assert_public_host=_assert_public_host,
        imap=_imap,
        redis=_redis,
        smtp=_smtp,
        decrypt_secret=decrypt_secret,
        encrypt_secret=encrypt_secret,
        hash_token=hash_token,
        settings=settings,
        call_test_account=test_account,
    )


def _session_key(token: str) -> str:
    return _auth_service()._session_key(token)


def _clean_host(value: str) -> str:
    return _auth_service()._clean_host(value)


def _assert_public_host(host: str, port: int) -> None:
    return _auth_service()._assert_public_host(host, port)


def normalized_config(
    *,
    address: str,
    username: str,
    password: str,
    display_name: str,
    imap_host: str,
    imap_port: int,
    imap_security: str,
    smtp_host: str,
    smtp_port: int,
    smtp_security: str,
) -> ExternalMailboxConfig:
    return _auth_service().normalized_config(address=address, username=username, password=password, display_name=display_name, imap_host=imap_host, imap_port=imap_port, imap_security=imap_security, smtp_host=smtp_host, smtp_port=smtp_port, smtp_security=smtp_security)


def _tls_context() -> ssl.SSLContext:
    # External providers are public services: never disable hostname or
    # certificate verification here.
    return ssl.create_default_context()


def _imap(config: ExternalMailboxConfig) -> imaplib.IMAP4:
    _assert_public_host(config.imap_host, config.imap_port)
    try:
        if config.imap_security == "ssl":
            client = imaplib.IMAP4_SSL(
                config.imap_host,
                config.imap_port,
                ssl_context=_tls_context(),
                timeout=settings.webmail_transport_timeout_seconds,
            )
        else:
            client = imaplib.IMAP4(
                config.imap_host,
                config.imap_port,
                timeout=settings.webmail_transport_timeout_seconds,
            )
            client.starttls(ssl_context=_tls_context())
        client.login(config.username, config.password)
        return client
    except (imaplib.IMAP4.error, OSError, ssl.SSLError) as exc:
        raise ExternalWebmailError("External mailbox authentication or IMAP connection failed") from exc


def _smtp(config: ExternalMailboxConfig):
    _assert_public_host(config.smtp_host, config.smtp_port)
    try:
        if config.smtp_security == "ssl":
            client = smtplib.SMTP_SSL(
                config.smtp_host,
                config.smtp_port,
                timeout=settings.webmail_transport_timeout_seconds,
                context=_tls_context(),
            )
            client.ehlo()
        else:
            client = smtplib.SMTP(
                config.smtp_host,
                config.smtp_port,
                timeout=settings.webmail_transport_timeout_seconds,
            )
            client.ehlo()
            client.starttls(context=_tls_context())
            client.ehlo()
        client.login(config.username, config.password)
        return client
    except (smtplib.SMTPException, OSError, ssl.SSLError) as exc:
        raise ExternalWebmailError("External mailbox authentication or SMTP connection failed") from exc


def test_account(config: ExternalMailboxConfig) -> None:
    return _auth_service().test_account(config)


def create_session(config: ExternalMailboxConfig) -> str:
    return _auth_service().create_session(config)


def session_config(token: str) -> ExternalMailboxConfig:
    return _auth_service().session_config(token)


def delete_session(token: str) -> None:
    return _auth_service().delete_session(token)


_folder_name = mailboxes._folder_name
_list_folder_names = mailboxes._list_folder_names
_folder_for = mailboxes._folder_for
_select = mailboxes._select
_fetch_raw = mailboxes._fetch_raw
_plain_body = mailboxes._plain_body
_attachments = mailboxes._attachments
_message_json = mailboxes._message_json
_ensure_folder = mailboxes._ensure_folder

_mailbox = mailboxes.ExternalMailbox(
    imap=lambda *args, **kwargs: _imap(*args, **kwargs),
    select=lambda *args, **kwargs: _select(*args, **kwargs),
    fetch_raw=lambda *args, **kwargs: _fetch_raw(*args, **kwargs),
    message_json=lambda *args, **kwargs: _message_json(*args, **kwargs),
    ensure_folder=lambda *args, **kwargs: _ensure_folder(*args, **kwargs),
    folder_for=lambda *args, **kwargs: _folder_for(*args, **kwargs),
    list_folder_names=lambda *args, **kwargs: _list_folder_names(*args, **kwargs),
)

folders = _mailbox.folders
folder_counts = _mailbox.folder_counts
messages = _mailbox.messages
message = _mailbox.message
set_flags = _mailbox.set_flags
move_message = _mailbox.move_message
delete_message = _mailbox.delete_message
attachment = _mailbox.attachment


def _sender_header(config: ExternalMailboxConfig) -> str:
    return formataddr((config.display_name, config.address)) if config.display_name else config.address


def _attachment_rows(attachments):
    return providers.attachment_rows(attachments, ExternalWebmailError, MAX_ATTACHMENT_BYTES)


_outgoing = providers.ProviderSender(
    error=ExternalWebmailError,
    label="external",
    sender=lambda *args, **kw: _sender_header(*args, **kw),
    attachment_rows=lambda *args, **kw: _attachment_rows(*args, **kw),
    smtp=lambda *args, **kw: _smtp(*args, **kw),
    imap=lambda *args, **kw: _imap(*args, **kw),
    list_folder_names=lambda *args, **kw: _list_folder_names(*args, **kw),
    folder_for=lambda *args, **kw: _folder_for(*args, **kw),
    ensure_folder=lambda *args, **kw: _ensure_folder(*args, **kw),
)

def send_message(
    config: ExternalMailboxConfig,
    to: list[str],
    cc: list[str],
    bcc: list[str],
    subject: str,
    body_text: str,
    attachments: list[dict] | None = None,
    in_reply_to: str = "",
    references: str = "",
) -> dict:
    return _outgoing.send(config, to=to, cc=cc, bcc=bcc, subject=subject,
        body_text=body_text, attachments=attachments, in_reply_to=in_reply_to,
        references=references)


def save_draft(config: ExternalMailboxConfig, to: list[str], cc: list[str], subject: str, body_text: str) -> dict:
    from app.services.mail_drafts import append_plain

    return append_plain(
        config, to, cc, subject, body_text, sender=_sender_header, imap=_imap,
        folder_names=_list_folder_names, folder_for=_folder_for, ensure_folder=_ensure_folder,
        failure=ExternalWebmailError("Unable to save external draft"),
    )
