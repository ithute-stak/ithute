"""Ithute bindings and compatibility exports for iMail."""

import re as re

from fastapi import HTTPException as HTTPException
from fastapi import Request as Request
from fastapi import Response as Response
from sqlalchemy.orm import Session as Session

from app.core.config import settings
from app.db.session import get_db
from app.services.external_webmail import (
    ExternalWebmailError,
    attachment,
    delete_message,
    delete_session,
    folder_counts,
    folders,
    messages,
    move_message,
    save_draft,
    send_message,
    session_config,
    set_flags,
)
from app.services.external_webmail_read import message as read_message
from app.services.external_webmail_setup import ExternalSetupError as ExternalSetupError
from app.services.external_webmail_setup import connect_external_account
from app.services.mail_workflows import bind_external_routes as _bind_routes
from app.services.security_audit import record_webmail_security_event
from app.services.security_controls import (
    SecurityControlUnavailable,
    clear_webmail_login_failures,
    record_webmail_login_failure,
    webmail_login_allowed,
)

_bound = _bind_routes(
    ExternalSetupError=ExternalSetupError,
    ExternalWebmailError=ExternalWebmailError,
    SecurityControlUnavailable=SecurityControlUnavailable,
    attachment=lambda *args, **kwargs: attachment(*args, **kwargs),
    clear_webmail_login_failures=clear_webmail_login_failures,
    connect_external_account=connect_external_account,
    delete_message=lambda *args, **kwargs: delete_message(*args, **kwargs),
    delete_session=delete_session,
    folder_counts=folder_counts,
    folders=lambda *args, **kwargs: folders(*args, **kwargs),
    get_db=get_db,
    messages=lambda *args, **kwargs: messages(*args, **kwargs),
    move_message=lambda *args, **kwargs: move_message(*args, **kwargs),
    read_message=read_message,
    record_webmail_login_failure=record_webmail_login_failure,
    record_webmail_security_event=record_webmail_security_event,
    save_draft=save_draft,
    send_message=lambda *args, **kwargs: send_message(*args, **kwargs),
    session_config=lambda *args, **kwargs: session_config(*args, **kwargs),
    set_flags=lambda *args, **kwargs: set_flags(*args, **kwargs),
    settings=settings,
    webmail_login_allowed=webmail_login_allowed,
)
router = _bound.router
UID_RE = _bound.UID_RE
CONTROL_CHARS_RE = _bound.CONTROL_CHARS_RE
EXTERNAL_COOKIE = _bound.EXTERNAL_COOKIE
ExternalLogin = _bound.ExternalLogin
ExternalFlags = _bound.ExternalFlags
ExternalMove = _bound.ExternalMove
ExternalAttachment = _bound.ExternalAttachment
ExternalSend = _bound.ExternalSend
ExternalDraft = _bound.ExternalDraft
_failure = _bound._failure
_config = _bound._config
_uid = _bound._uid
_client_ip = _bound._client_ip
_security_event = _bound._security_event
_safe_attachment_name = _bound._safe_attachment_name
_auth_service = _bound._auth_service
_record_auth_failure = _bound._record_auth_failure
login = _bound.login
session = _bound.session
logout = _bound.logout
list_folders = _bound.list_folders
counts = _bound.counts
list_messages = _bound.list_messages
get_message = _bound.get_message
update_flags = _bound.update_flags
move = _bound.move
remove = _bound.remove
download_attachment = _bound.download_attachment
draft = _bound.draft
identity = _bound.identity
compose = _bound.compose
