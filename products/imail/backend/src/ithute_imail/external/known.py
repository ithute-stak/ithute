"""External known. Bind a fresh instance to the supplied infrastructure."""

from types import SimpleNamespace

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from ..auth import known as known_auth


def bind(
    *,
    EXTERNAL_COOKIE,
    SecurityControlUnavailable,
    _client_ip,
    _failure,
    _record_auth_failure,
    _security_event,
    clear_webmail_login_failures,
    connect_known_external_account,
    delete_session,
    get_db,
    settings,
    webmail_login_allowed,
):
    router = APIRouter(prefix="/webmail/external", tags=["external-webmail"])

    class KnownExternalLogin(BaseModel):
        address: EmailStr
        password: str = Field(min_length=1, max_length=512)

    def _auth_service():
        return known_auth.KnownLogin(
            EXTERNAL_COOKIE=EXTERNAL_COOKIE,
            SecurityControlUnavailable=SecurityControlUnavailable,
            client_ip=_client_ip,
            failure=_failure,
            record_auth_failure=_record_auth_failure,
            security_event=_security_event,
            clear_webmail_login_failures=clear_webmail_login_failures,
            connect_known_external_account=connect_known_external_account,
            delete_session=delete_session,
            settings=settings,
            webmail_login_allowed=webmail_login_allowed,
        )

    @router.post("/known-session")
    def known_login(
        payload: KnownExternalLogin,
        request: Request,
        response: Response,
        db: Session = Depends(get_db),
    ):
        """Fast login for an external mailbox that iMail has verified before.

        This endpoint never performs server discovery. If the mailbox is unknown,
        callers get a quick 404 and can send the user through external setup once.
        """
        return _auth_service().known_login(payload, request, response, db)

    return SimpleNamespace(
        router=router,
        KnownExternalLogin=KnownExternalLogin,
        _auth_service=_auth_service,
        known_login=known_login,
    )
