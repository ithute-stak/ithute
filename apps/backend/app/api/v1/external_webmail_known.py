"""Ithute bindings and compatibility exports for iMail."""

from fastapi import Request as Request
from fastapi import Response as Response
from sqlalchemy.orm import Session as Session

from app.api.v1.external_webmail import (
    EXTERNAL_COOKIE,
    _client_ip,
    _failure,
    _record_auth_failure,
    _security_event,
)
from app.core.config import settings
from app.db.session import get_db
from app.services.external_webmail import ExternalWebmailError as ExternalWebmailError
from app.services.external_webmail import delete_session
from app.services.external_webmail_setup import ExternalSetupError as ExternalSetupError
from app.services.external_webmail_setup import connect_known_external_account
from app.services.mail_workflows import bind_external_known as _bind_known
from app.services.security_controls import (
    SecurityControlUnavailable,
    clear_webmail_login_failures,
    webmail_login_allowed,
)

_bound = _bind_known(
    EXTERNAL_COOKIE=EXTERNAL_COOKIE,
    SecurityControlUnavailable=SecurityControlUnavailable,
    _client_ip=_client_ip,
    _failure=_failure,
    _record_auth_failure=_record_auth_failure,
    _security_event=_security_event,
    clear_webmail_login_failures=clear_webmail_login_failures,
    connect_known_external_account=connect_known_external_account,
    delete_session=delete_session,
    get_db=get_db,
    settings=settings,
    webmail_login_allowed=webmail_login_allowed,
)
router = _bound.router
KnownExternalLogin = _bound.KnownExternalLogin
_auth_service = _bound._auth_service
known_login = _bound.known_login
