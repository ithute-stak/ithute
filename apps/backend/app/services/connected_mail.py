from __future__ import annotations

from app.services.mail_auth import oauth as oauth_auth
import imaplib
from app.services.mail_inbox import providers as mailboxes
from app.services.mail_compose import providers
import smtplib as smtplib
import ssl
from email.utils import formataddr

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import decrypt_secret, encrypt_secret
from app.models import ConnectedMailAccount
from app.services.external_webmail import (
    _assert_public_host,
    _attachment_rows,
    _ensure_folder,
    _fetch_raw,
    _folder_for,
    _list_folder_names,
    _message_json,
    _select,
    _tls_context,
)
from app.services.mail_oauth import MailOAuthError, refresh_access_token, xoauth2_bytes, xoauth2_smtp_value


ConnectedMailError = mailboxes.ConnectedMailError

ConnectedConfig = oauth_auth.ConnectedConfig


def _auth_service():
    return oauth_auth.ConnectedCredentials(
        MailOAuthError=MailOAuthError,
        imap=_imap,
        smtp=_smtp,
        decrypt_secret=decrypt_secret,
        encrypt_secret=encrypt_secret,
        refresh_access_token=refresh_access_token,
    )


def _decrypt(value: str | None) -> str:
    return _auth_service()._decrypt(value)


def _fresh_oauth(account: ConnectedMailAccount, db: Session) -> str:
    return _auth_service()._fresh_oauth(account, db)


def config_for_account(account: ConnectedMailAccount, db: Session) -> ConnectedConfig:
    return _auth_service().config_for_account(account, db)


def _imap(config: ConnectedConfig) -> imaplib.IMAP4:
    _assert_public_host(config.imap_host, config.imap_port)
    client = None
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
        if config.auth_type == "oauth":
            client.authenticate("XOAUTH2", lambda _challenge: xoauth2_bytes(config.username, config.access_token))
        else:
            client.login(config.username, config.password)
        return client
    except (imaplib.IMAP4.error, OSError, ssl.SSLError) as exc:
        if client is not None:
            try:
                client.logout()
            except Exception:
                pass
        raise ConnectedMailError("Connected mailbox authentication or IMAP connection failed") from exc


def _smtp(config: ConnectedConfig):
    _assert_public_host(config.smtp_host, config.smtp_port)
    client = None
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
        if config.auth_type == "oauth":
            code, response = client.docmd("AUTH", "XOAUTH2 " + xoauth2_smtp_value(config.username, config.access_token))
            if code != 235:
                raise smtplib.SMTPAuthenticationError(code, response)
        else:
            client.login(config.username, config.password)
        return client
    except (smtplib.SMTPException, OSError, ssl.SSLError) as exc:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
        raise ConnectedMailError("Connected mailbox authentication or SMTP connection failed") from exc


def test_account(config: ConnectedConfig) -> None:
    return _auth_service().test_account(config)


_mailbox = mailboxes.ConnectedMailbox(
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


def _sender(config: ConnectedConfig) -> str:
    return formataddr((config.display_name, config.address)) if config.display_name else config.address


_outgoing = providers.ProviderSender(
    error=ConnectedMailError,
    label="connected-account",
    sender=lambda *args, **kw: _sender(*args, **kw),
    attachment_rows=lambda *args, **kw: _attachment_rows(*args, **kw),
    smtp=lambda *args, **kw: _smtp(*args, **kw),
    imap=lambda *args, **kw: _imap(*args, **kw),
    list_folder_names=lambda *args, **kw: _list_folder_names(*args, **kw),
    folder_for=lambda *args, **kw: _folder_for(*args, **kw),
    ensure_folder=lambda *args, **kw: _ensure_folder(*args, **kw),
)

def send_message(
    config: ConnectedConfig,
    *,
    to: list[str],
    cc: list[str],
    bcc: list[str],
    subject: str,
    body_text: str,
    body_html: str = "",
    attachments: list[dict] | None = None,
    in_reply_to: str = "",
    references: str = "",
) -> dict:
    return _outgoing.send(config, to=to, cc=cc, bcc=bcc, subject=subject,
        body_text=body_text or "", attachments=attachments, in_reply_to=in_reply_to,
        references=references, body_html=body_html)


def save_draft(config: ConnectedConfig, *, to: list[str], cc: list[str], subject: str, body_text: str) -> dict:
    from app.services.mail_drafts import append_plain

    return append_plain(
        config, to, cc, subject, body_text, sender=_sender, imap=_imap,
        folder_names=_list_folder_names, folder_for=_folder_for, ensure_folder=_ensure_folder,
        failure=ConnectedMailError("Unable to save connected-account draft"),
    )
