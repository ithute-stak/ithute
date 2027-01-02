"""Ithute bindings and compatibility exports for iMail."""

from fastapi import HTTPException as HTTPException
from fastapi import Request as Request
from sqlalchemy.orm import Session as Session

from app.api.v1.external_webmail import (
    _client_ip,
    _record_auth_failure,
    _security_event,
)
from app.db.session import get_db
from app.services.external_webmail import ExternalWebmailError as ExternalWebmailError
from app.services.external_webmail import delete_session, normalized_config
from app.services.external_webmail_setup import (
    _persist_verified_session,
    _probe_imap,
    _probe_smtp,
)
from app.services.mail_workflows import bind_external_registration as _bind_registration
from app.services.security_controls import (
    SecurityControlUnavailable,
    clear_webmail_login_failures,
    webmail_login_allowed,
)

_bound = _bind_registration(
    SecurityControlUnavailable=SecurityControlUnavailable,
    _client_ip=_client_ip,
    _persist_verified_session=lambda *args, **kwargs: _persist_verified_session(
        *args, **kwargs
    ),
    _probe_imap=lambda *args, **kwargs: _probe_imap(*args, **kwargs),
    _probe_smtp=lambda *args, **kwargs: _probe_smtp(*args, **kwargs),
    _record_auth_failure=_record_auth_failure,
    _security_event=_security_event,
    clear_webmail_login_failures=clear_webmail_login_failures,
    delete_session=delete_session,
    get_db=get_db,
    normalized_config=normalized_config,
    webmail_login_allowed=webmail_login_allowed,
)
router = _bound.router
VerifiedExternalLogin = _bound.VerifiedExternalLogin
_auth_service = _bound._auth_service
_setup_error = _bound._setup_error
register_verified_external = _bound.register_verified_external
