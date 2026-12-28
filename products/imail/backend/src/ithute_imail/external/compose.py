"""External compose. Bind a fresh instance to the supplied infrastructure."""

import imaplib
import smtplib as smtplib
from datetime import datetime
from email.message import EmailMessage
from types import SimpleNamespace

from fastapi import APIRouter, HTTPException

from ..compose import external
from ..drafts import rich


def bind(
    *,
    EXTERNAL_COOKIE,
    ExternalWebmailError,
    _attachment_rows,
    _ensure_folder,
    _folder_for,
    _imap,
    _list_folder_names,
    _sender_header,
    _smtp,
    session_config,
):
    router = APIRouter(prefix="/webmail/external", tags=["external-webmail-rich"])

    _ALLOWED_TAGS = external._ALLOWED_TAGS
    _ALLOWED_STYLE_PROPERTIES = external._ALLOWED_STYLE_PROPERTIES
    _STYLE_VALUE_RE = external._STYLE_VALUE_RE
    RichAttachment = external.RichAttachment
    RichSend = external.RichSend

    RichDraft = rich.RichDraft

    _MailHtmlSanitizer = external._MailHtmlSanitizer
    _sanitize_html = external._sanitize_html

    def _config(token: str | None):
        try:
            return session_config(token or "")
        except ExternalWebmailError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    def _message(config, **kwargs):
        return external.message(
            config,
            _sender_header=_sender_header,
            _attachment_rows=_attachment_rows,
            **kwargs,
        )

    def _append(
        config, folder_role: str, fallback: str, msg: EmailMessage, flags: str
    ) -> str:
        client = _imap(config)
        try:
            names = _list_folder_names(client)
            target = _folder_for(names, folder_role) or fallback
            _ensure_folder(client, target)
            status, _ = client.append(
                target,
                flags,
                imaplib.Time2Internaldate(datetime.now().timestamp()),
                msg.as_bytes(),
            )
            if status != "OK":
                raise ExternalWebmailError(f"Unable to save message in {target}")
            return target
        finally:
            try:
                client.logout()
            except Exception:
                pass

    send_rich = external.register_external_send(
        router,
        cookie=EXTERNAL_COOKIE,
        config_for=lambda token: _config(token),
        build_message=lambda *args, **kwargs: _message(*args, **kwargs),
        smtp_for=lambda config: _smtp(config),
        append=lambda *args: _append(*args),
        error=ExternalWebmailError,
    )

    save_rich_draft = rich.register_external_draft(
        router,
        cookie=EXTERNAL_COOKIE,
        config_for=lambda token: _config(token),
        message=lambda *args, **kwargs: _message(*args, **kwargs),
        append=lambda *args: _append(*args),
        error=ExternalWebmailError,
    )

    return SimpleNamespace(
        router=router,
        _ALLOWED_TAGS=_ALLOWED_TAGS,
        _ALLOWED_STYLE_PROPERTIES=_ALLOWED_STYLE_PROPERTIES,
        _STYLE_VALUE_RE=_STYLE_VALUE_RE,
        RichAttachment=RichAttachment,
        RichSend=RichSend,
        RichDraft=RichDraft,
        _MailHtmlSanitizer=_MailHtmlSanitizer,
        _sanitize_html=_sanitize_html,
        _config=_config,
        _message=_message,
        _append=_append,
        send_rich=send_rich,
        save_rich_draft=save_rich_draft,
    )
