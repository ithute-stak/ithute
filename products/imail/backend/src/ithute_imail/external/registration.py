"""External registration. Bind a fresh instance to the supplied infrastructure."""

from types import SimpleNamespace

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from ..auth import registration as registration_auth


def bind(
    *,
    SecurityControlUnavailable,
    _client_ip,
    _persist_verified_session,
    _probe_imap,
    _probe_smtp,
    _record_auth_failure,
    _security_event,
    clear_webmail_login_failures,
    delete_session,
    get_db,
    normalized_config,
    webmail_login_allowed,
):
    router = APIRouter(prefix="/webmail/external", tags=["external-webmail"])

    class VerifiedExternalLogin(BaseModel):
        address: EmailStr
        password: str = Field(min_length=1, max_length=512)
        username: str = Field(default="", max_length=320)
        display_name: str = Field(default="", max_length=255)
        imap_host: str = Field(min_length=1, max_length=253)
        imap_port: int = Field(ge=1, le=65535)
        imap_security: str = Field(min_length=1, max_length=20)
        smtp_host: str = Field(min_length=1, max_length=253)
        smtp_port: int = Field(ge=1, le=65535)
        smtp_security: str = Field(min_length=1, max_length=20)

    def _auth_service():
        return registration_auth.Registration(
            SecurityControlUnavailable=SecurityControlUnavailable,
            client_ip=_client_ip,
            persist_verified_session=_persist_verified_session,
            probe_imap=_probe_imap,
            probe_smtp=_probe_smtp,
            record_auth_failure=_record_auth_failure,
            security_event=_security_event,
            clear_webmail_login_failures=clear_webmail_login_failures,
            delete_session=delete_session,
            normalized_config=normalized_config,
            webmail_login_allowed=webmail_login_allowed,
        )

    def _setup_error(
        message: str, *, authentication_failed: bool = False
    ) -> HTTPException:
        return _auth_service()._setup_error(
            message, authentication_failed=authentication_failed
        )

    @router.post("/register-known", status_code=201)
    def register_verified_external(
        payload: VerifiedExternalLogin,
        request: Request,
        db: Session = Depends(get_db),
    ):
        """Remember settings already discovered and verified by iMail.

        The server verifies the exact IMAP and SMTP endpoints once. It does not run
        hostname/port discovery again and does not create a browser/mobile login
        session. Later normal mailbox login uses the remembered profile directly.
        """
        return _auth_service().register_verified_external(payload, request, db)

    return SimpleNamespace(
        router=router,
        VerifiedExternalLogin=VerifiedExternalLogin,
        _auth_service=_auth_service,
        _setup_error=_setup_error,
        register_verified_external=register_verified_external,
    )
