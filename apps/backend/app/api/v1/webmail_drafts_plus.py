"""Ithute bindings and compatibility exports for iMail."""

from app.api.v1.external_webmail import EXTERNAL_COOKIE
from app.core.config import settings
from app.services.external_webmail import (
    ExternalWebmailError,
    session_config,
)
from app.services.external_webmail import _attachment_rows as external_attachment_rows
from app.services.external_webmail import _ensure_folder as external_ensure_folder
from app.services.external_webmail import _folder_for as external_folder_for
from app.services.external_webmail import _imap as external_imap
from app.services.external_webmail import _list_folder_names as external_folder_names
from app.services.external_webmail import _sender_header as external_sender_header
from app.services.mail_workflows import bind_drafts_full as _bind_full
from app.services.webmail import (
    WebmailError,
    _ensure_folder,
    _imap,
    sender_header,
    session_credentials,
)
from app.services.webmail_polish import _attachment_payloads

_bound = _bind_full(
    EXTERNAL_COOKIE=EXTERNAL_COOKIE,
    ExternalWebmailError=ExternalWebmailError,
    WebmailError=WebmailError,
    _attachment_payloads=_attachment_payloads,
    _ensure_folder=lambda *args, **kwargs: _ensure_folder(*args, **kwargs),
    _imap=lambda *args, **kwargs: _imap(*args, **kwargs),
    external_attachment_rows=external_attachment_rows,
    external_ensure_folder=external_ensure_folder,
    external_folder_for=external_folder_for,
    external_folder_names=external_folder_names,
    external_imap=external_imap,
    external_sender_header=external_sender_header,
    sender_header=lambda *args, **kwargs: sender_header(*args, **kwargs),
    session_config=lambda *args, **kwargs: session_config(*args, **kwargs),
    session_credentials=session_credentials,
    settings=settings,
)
router = _bound.router
DraftAttachment = _bound.DraftAttachment
FullDraft = _bound.FullDraft
_headers = _bound._headers
_payload = _bound._payload
save_internal_full_draft = _bound.save_internal_full_draft
save_external_full_draft = _bound.save_external_full_draft
