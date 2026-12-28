"""Ithute bindings and compatibility exports for iMail."""

import imaplib as imaplib
import smtplib as smtplib
from datetime import datetime as datetime

from fastapi import HTTPException as HTTPException

from app.api.v1.external_webmail import EXTERNAL_COOKIE
from app.services.external_webmail import (
    ExternalWebmailError,
    _attachment_rows,
    _ensure_folder,
    _folder_for,
    _imap,
    _list_folder_names,
    _sender_header,
    _smtp,
    session_config,
)
from app.services.mail_workflows import bind_external_compose as _bind_compose

_bound = _bind_compose(
    EXTERNAL_COOKIE=EXTERNAL_COOKIE,
    ExternalWebmailError=ExternalWebmailError,
    _attachment_rows=_attachment_rows,
    _ensure_folder=lambda *args, **kwargs: _ensure_folder(*args, **kwargs),
    _folder_for=_folder_for,
    _imap=lambda *args, **kwargs: _imap(*args, **kwargs),
    _list_folder_names=_list_folder_names,
    _sender_header=_sender_header,
    _smtp=_smtp,
    session_config=lambda *args, **kwargs: session_config(*args, **kwargs),
)
router = _bound.router
_ALLOWED_TAGS = _bound._ALLOWED_TAGS
_ALLOWED_STYLE_PROPERTIES = _bound._ALLOWED_STYLE_PROPERTIES
_STYLE_VALUE_RE = _bound._STYLE_VALUE_RE
RichAttachment = _bound.RichAttachment
RichSend = _bound.RichSend
RichDraft = _bound.RichDraft
_MailHtmlSanitizer = _bound._MailHtmlSanitizer
_sanitize_html = _bound._sanitize_html
_config = _bound._config
_message = _bound._message
_append = _bound._append
send_rich = _bound.send_rich
save_rich_draft = _bound.save_rich_draft
