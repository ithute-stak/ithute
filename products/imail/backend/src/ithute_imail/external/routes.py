"""External routes. Bind a fresh instance to the supplied infrastructure."""

import re
from types import SimpleNamespace
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from ..auth import external_login as external_login_auth
from ..settings import routes as settings_routes


def bind(
    *,
    ExternalSetupError,
    ExternalWebmailError,
    SecurityControlUnavailable,
    attachment,
    clear_webmail_login_failures,
    connect_external_account,
    delete_message,
    delete_session,
    folder_counts,
    folders,
    get_db,
    messages,
    move_message,
    read_message,
    record_webmail_login_failure,
    record_webmail_security_event,
    save_draft,
    send_message,
    session_config,
    set_flags,
    settings,
    webmail_login_allowed,
):
    router = APIRouter(prefix="/webmail/external", tags=["external-webmail"])
    UID_RE = re.compile(r"^[0-9]+$")
    CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")
    EXTERNAL_COOKIE = f"{settings.webmail_session_cookie_name}_external"

    class ExternalLogin(BaseModel):
        manual: bool = False
        address: EmailStr
        password: str = Field(min_length=1, max_length=512)
        username: str = Field(default="", max_length=320)
        display_name: str = Field(default="", max_length=255)
        imap_host: str = Field(default="", max_length=253)
        imap_port: int = Field(default=993, ge=1, le=65535)
        imap_security: str = Field(default="ssl", max_length=20)
        smtp_host: str = Field(default="", max_length=253)
        smtp_port: int = Field(default=587, ge=1, le=65535)
        smtp_security: str = Field(default="starttls", max_length=20)

    class ExternalFlags(BaseModel):
        seen: bool | None = None
        flagged: bool | None = None
        answered: bool | None = None

    class ExternalMove(BaseModel):
        destination: str = Field(min_length=1, max_length=255)

    class ExternalAttachment(BaseModel):
        filename: str = Field(min_length=1, max_length=255)
        content_type: str = Field(
            default="application/octet-stream", min_length=1, max_length=255
        )
        content_b64: str = Field(min_length=1, max_length=25_000_000)

    class ExternalSend(BaseModel):
        to: list[EmailStr] = Field(min_length=1, max_length=100)
        cc: list[EmailStr] = Field(default_factory=list, max_length=100)
        bcc: list[EmailStr] = Field(default_factory=list, max_length=100)
        subject: str = Field(default="", max_length=998)
        body_text: str = Field(default="", max_length=2_000_000)
        attachments: list[ExternalAttachment] = Field(
            default_factory=list, max_length=20
        )
        in_reply_to: str = Field(default="", max_length=998)
        references: str = Field(default="", max_length=4000)

    class ExternalDraft(BaseModel):
        to: list[EmailStr] = Field(default_factory=list, max_length=100)
        cc: list[EmailStr] = Field(default_factory=list, max_length=100)
        subject: str = Field(default="", max_length=998)
        body_text: str = Field(default="", max_length=2_000_000)

    def _failure(exc: ExternalWebmailError, status: int = 503) -> HTTPException:
        text = str(exc)
        lower = text.lower()
        if isinstance(exc, ExternalSetupError):
            status = 401 if exc.authentication_failed else 422
        elif "session" in lower or "authentication" in lower:
            status = 401
        elif "not found" in lower:
            status = 404
        elif "not allowed" in lower or "valid" in lower or "must be" in lower:
            status = 422
        return HTTPException(status_code=status, detail=text)

    def _config(token: str | None):
        try:
            return session_config(token or "")
        except ExternalWebmailError as exc:
            raise _failure(exc, 401) from exc

    def _uid(value: str) -> str:
        if not UID_RE.fullmatch(value):
            raise HTTPException(status_code=422, detail="Invalid IMAP UID")
        return value

    def _client_ip(request: Request) -> str:
        return request.client.host if request.client else "unknown"

    def _security_event(
        db: Session,
        request: Request,
        address: str,
        action: str,
        outcome: str,
        retry_after: int | None = None,
    ) -> None:
        try:
            record_webmail_security_event(
                db,
                action=action,
                address=address,
                client_ip=_client_ip(request),
                user_agent=request.headers.get("user-agent"),
                request_id=getattr(request.state, "request_id", None),
                outcome=outcome,
                retry_after=retry_after,
            )
            db.commit()
        except Exception as exc:
            db.rollback()
            raise HTTPException(
                status_code=503, detail="Security audit service is unavailable"
            ) from exc

    def _safe_attachment_name(filename: str) -> str:
        value = (
            CONTROL_CHARS_RE.sub(" ", filename or "")
            .replace("/", "_")
            .replace("\\", "_")
            .strip(" .")
        )
        return (value or "attachment.bin")[:180]

    def _auth_service():
        return external_login_auth.ExternalLoginFlow(
            EXTERNAL_COOKIE=EXTERNAL_COOKIE,
            SecurityControlUnavailable=SecurityControlUnavailable,
            client_ip=_client_ip,
            config=_config,
            failure=_failure,
            security_event=_security_event,
            clear_webmail_login_failures=clear_webmail_login_failures,
            connect_external_account=connect_external_account,
            delete_session=delete_session,
            record_webmail_login_failure=record_webmail_login_failure,
            settings=settings,
            webmail_login_allowed=webmail_login_allowed,
        )

    def _record_auth_failure(
        db: Session, request: Request, address: str, client_ip: str, exc: Exception
    ) -> None:
        return _auth_service()._record_auth_failure(
            db, request, address, client_ip, exc
        )

    # Called by external_webmail_smart; that router owns POST /session.
    def login(
        payload: ExternalLogin,
        request: Request,
        response: Response,
        db: Session = Depends(get_db),
    ):
        return _auth_service().login(payload, request, response, db)

    @router.get("/session")
    def session(token: Annotated[str | None, Cookie(alias=EXTERNAL_COOKIE)] = None):
        return _auth_service().session(token)

    @router.delete("/session", status_code=204)
    def logout(
        response: Response,
        token: Annotated[str | None, Cookie(alias=EXTERNAL_COOKIE)] = None,
    ):
        return _auth_service().logout(response, token)

    @router.get("/folders")
    def list_folders(
        token: Annotated[str | None, Cookie(alias=EXTERNAL_COOKIE)] = None,
    ):
        try:
            return {"items": folders(_config(token))}
        except ExternalWebmailError as exc:
            raise _failure(exc) from exc

    # Exact folder-count router owns GET /folder-counts.
    def counts(token: Annotated[str | None, Cookie(alias=EXTERNAL_COOKIE)] = None):
        try:
            return {"items": folder_counts(_config(token))}
        except ExternalWebmailError as exc:
            raise _failure(exc) from exc

    @router.get("/messages")
    def list_messages(
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0, le=100000),
        q: str = Query(default="", max_length=255),
        token: Annotated[str | None, Cookie(alias=EXTERNAL_COOKIE)] = None,
    ):
        try:
            return messages(
                _config(token), folder=folder, limit=limit, offset=offset, query=q
            )
        except ExternalWebmailError as exc:
            raise _failure(exc) from exc

    @router.get("/messages/{uid}")
    def get_message(
        uid: str,
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        token: Annotated[str | None, Cookie(alias=EXTERNAL_COOKIE)] = None,
    ):
        try:
            return read_message(_config(token), _uid(uid), folder=folder)
        except ExternalWebmailError as exc:
            raise _failure(exc) from exc

    @router.patch("/messages/{uid}/flags")
    def update_flags(
        uid: str,
        payload: ExternalFlags,
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        token: Annotated[str | None, Cookie(alias=EXTERNAL_COOKIE)] = None,
    ):
        try:
            return set_flags(
                _config(token),
                _uid(uid),
                folder,
                payload.seen,
                payload.flagged,
                payload.answered,
            )
        except ExternalWebmailError as exc:
            raise _failure(exc) from exc

    @router.post("/messages/{uid}/move")
    def move(
        uid: str,
        payload: ExternalMove,
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        token: Annotated[str | None, Cookie(alias=EXTERNAL_COOKIE)] = None,
    ):
        try:
            return move_message(_config(token), _uid(uid), folder, payload.destination)
        except ExternalWebmailError as exc:
            raise _failure(exc, 409) from exc

    @router.delete("/messages/{uid}")
    def remove(
        uid: str,
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        token: Annotated[str | None, Cookie(alias=EXTERNAL_COOKIE)] = None,
    ):
        try:
            return delete_message(_config(token), _uid(uid), folder)
        except ExternalWebmailError as exc:
            raise _failure(exc) from exc

    @router.get("/messages/{uid}/attachments/{index}")
    def download_attachment(
        uid: str,
        index: int,
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        token: Annotated[str | None, Cookie(alias=EXTERNAL_COOKIE)] = None,
    ):
        try:
            filename, _content_type, payload = attachment(
                _config(token), _uid(uid), folder, index
            )
        except ExternalWebmailError as exc:
            raise _failure(exc) from exc
        safe_name = _safe_attachment_name(filename)
        return Response(
            content=payload,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f"attachment; filename*=UTF-8''{quote(safe_name)}",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "sandbox; default-src 'none'",
                "Cache-Control": "private, no-store",
            },
        )

    # Rich alias router owns POST /drafts.
    def draft(
        payload: ExternalDraft,
        token: Annotated[str | None, Cookie(alias=EXTERNAL_COOKIE)] = None,
    ):
        try:
            return save_draft(
                _config(token),
                [str(value).lower() for value in payload.to],
                [str(value).lower() for value in payload.cc],
                payload.subject,
                payload.body_text,
            )
        except ExternalWebmailError as exc:
            raise _failure(exc) from exc

    identity = settings_routes.register_external_identity(
        router,
        cookie=EXTERNAL_COOKIE,
        config_for=lambda token: _config(token),
    )

    # Rich alias router owns POST /send.
    def compose(
        payload: ExternalSend,
        token: Annotated[str | None, Cookie(alias=EXTERNAL_COOKIE)] = None,
    ):
        try:
            return send_message(
                _config(token),
                [str(value).lower() for value in payload.to],
                [str(value).lower() for value in payload.cc],
                [str(value).lower() for value in payload.bcc],
                payload.subject,
                payload.body_text,
                [item.model_dump() for item in payload.attachments],
                payload.in_reply_to,
                payload.references,
            )
        except ExternalWebmailError as exc:
            raise _failure(exc) from exc

    return SimpleNamespace(
        router=router,
        UID_RE=UID_RE,
        CONTROL_CHARS_RE=CONTROL_CHARS_RE,
        EXTERNAL_COOKIE=EXTERNAL_COOKIE,
        ExternalLogin=ExternalLogin,
        ExternalFlags=ExternalFlags,
        ExternalMove=ExternalMove,
        ExternalAttachment=ExternalAttachment,
        ExternalSend=ExternalSend,
        ExternalDraft=ExternalDraft,
        _failure=_failure,
        _config=_config,
        _uid=_uid,
        _client_ip=_client_ip,
        _security_event=_security_event,
        _safe_attachment_name=_safe_attachment_name,
        _auth_service=_auth_service,
        _record_auth_failure=_record_auth_failure,
        login=login,
        session=session,
        logout=logout,
        list_folders=list_folders,
        counts=counts,
        list_messages=list_messages,
        get_message=get_message,
        update_flags=update_flags,
        move=move,
        remove=remove,
        download_attachment=download_attachment,
        draft=draft,
        identity=identity,
        compose=compose,
    )
