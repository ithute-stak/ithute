"""Ithute bindings and compatibility exports for iMail."""

import re as re

from fastapi import HTTPException as HTTPException

from app.api.v1.external_webmail import EXTERNAL_COOKIE
from app.core.config import settings
from app.services.external_webmail import (
    ExternalWebmailError,
    session_config,
)
from app.services.external_webmail import _fetch_raw as external_fetch_raw
from app.services.external_webmail import _imap as external_imap
from app.services.external_webmail import _select as external_select
from app.services.mail_workflows import bind_inbox_content as _bind_content
from app.services.webmail import (
    WebmailError,
    _fetch_raw,
    _imap,
    _mail_images,
    _select,
    session_credentials,
)

_bound = _bind_content(
    EXTERNAL_COOKIE=EXTERNAL_COOKIE,
    ExternalWebmailError=ExternalWebmailError,
    WebmailError=WebmailError,
    _fetch_raw=lambda *args, **kwargs: _fetch_raw(*args, **kwargs),
    _imap=lambda *args, **kwargs: _imap(*args, **kwargs),
    _mail_images=_mail_images,
    _select=lambda *args, **kwargs: _select(*args, **kwargs),
    external_fetch_raw=external_fetch_raw,
    external_imap=external_imap,
    external_select=external_select,
    session_config=lambda *args, **kwargs: session_config(*args, **kwargs),
    session_credentials=session_credentials,
    settings=settings,
)
router = _bound.router
ALLOWED_TAGS = _bound.ALLOWED_TAGS
ALLOWED_ATTRIBUTES = _bound.ALLOWED_ATTRIBUTES
CSS_SANITIZER = _bound.CSS_SANITIZER
EMPTY_SAFE_LINK_RE = _bound.EMPTY_SAFE_LINK_RE
SCRIPT_STYLE_RE = _bound.SCRIPT_STYLE_RE
_part_text = _bound._part_text
_html_body = _bound._html_body
_uid = _bound._uid
internal_content = _bound.internal_content
external_content = _bound.external_content
