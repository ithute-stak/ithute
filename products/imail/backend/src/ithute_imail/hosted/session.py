"""Hosted session. Bind a fresh instance to the supplied infrastructure."""

import re
from types import SimpleNamespace
from typing import Annotated
from uuid import UUID as ArchiveId

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, BeforeValidator, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import accounts as accounts_auth
from ..compose import routes as send_routes
from ..contacts import (
    ContactHandlers,
)
from ..drafts import (
    make_draft_model,
)
from ..inbox import routes as inbox_routes
from ..settings import routes


def bind(
    *,
    MailNode,
    Mailbox,
    MailboxStatus,
    MailboxStorageType,
    SecurityControlUnavailable,
    WebmailError,
    account_registry,
    clear_webmail_login_failures,
    contact_store,
    create_session,
    delete_session,
    folders,
    get_db,
    imail_push,
    messages,
    normalize_destination,
    record_webmail_login_failure,
    record_webmail_security_event,
    session_credentials,
    settings,
    webmail_login_allowed,
    call_scoped_credentials=None,
    call_authenticate_mailbox=None,
    resolve_transport=None,
):
    contact_handlers = ContactHandlers(
        store=contact_store,
        folders=lambda *args: folders(*args),
        messages=lambda *args, **kwargs: messages(*args, **kwargs),
    )

    router = APIRouter(prefix="/webmail", tags=["webmail"])
    UID_RE = re.compile(r"^[0-9]+$")
    CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")

    def _normalize_webmail_address(value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("destination must be an email address")
        try:
            return normalize_destination(value)
        except ValueError as exc:
            raise ValueError(str(exc)) from exc

    WebmailAddress = Annotated[str, BeforeValidator(_normalize_webmail_address)]

    class WebmailLogin(BaseModel):
        address: WebmailAddress = Field(min_length=3, max_length=320)
        password: str = Field(min_length=1, max_length=512)
        remember_me: bool | None = None

    class WebmailAttachment(BaseModel):
        invoice_ticket: str | None = Field(
            default=None, min_length=1, max_length=600000
        )
        invoice_id: ArchiveId | None = None
        invoice_revision: int = Field(default=0, ge=0, lt=2147483647)
        filename: str = Field(min_length=1, max_length=255)
        content_type: str = Field(
            default="application/octet-stream", min_length=1, max_length=255
        )
        content_b64: str = Field(min_length=1, max_length=25_000_000)

    WebmailSend, WebmailRichSend = send_routes.send_models(
        WebmailAddress, WebmailAttachment
    )
    WebmailDraft = make_draft_model(WebmailAddress, WebmailAttachment)

    WebmailFlags = inbox_routes.WebmailFlags
    WebmailMove = inbox_routes.WebmailMove

    WebmailSignature = routes.WebmailSignature
    WebmailIdentity = routes.WebmailIdentity

    class MailIntelligenceVerdict(BaseModel):
        label: str = Field(pattern=r"^(legitimate|phishing|bec)$")
        confidence: float = Field(ge=0.80, le=1.0)

    def _failure(exc: WebmailError, status: int = 503) -> HTTPException:
        text = str(exc)
        if "session" in text.lower() or "authentication" in text.lower():
            status = 401
        elif "not found" in text.lower():
            status = 404
        return HTTPException(status_code=status, detail=text)

    def _auth_service():
        return accounts_auth.HostedAccounts(
            SecurityControlUnavailable=SecurityControlUnavailable,
            WebmailLogin=WebmailLogin,
            call_authenticate_mailbox=call_authenticate_mailbox,
            client_ip=_client_ip,
            failure=_failure,
            mailbox_transport=resolve_transport or _mailbox_transport,
            call_scoped_credentials=call_scoped_credentials,
            security_event=_security_event,
            account_registry=account_registry,
            clear_webmail_login_failures=clear_webmail_login_failures,
            create_session=create_session,
            delete_session=delete_session,
            record_webmail_login_failure=record_webmail_login_failure,
            session_credentials=session_credentials,
            settings=settings,
            webmail_login_allowed=webmail_login_allowed,
        )

    def _credentials(token: str | None) -> tuple[str, str]:
        return _auth_service()._credentials(token)

    def _scoped_credentials(
        request: Request,
        token: Annotated[
            str | None, Cookie(alias=settings.webmail_session_cookie_name)
        ] = None,
    ) -> tuple[str, str]:
        """Explicit selector takes precedence; never fall back on invalid scope.

        Kept separate from legacy routes until the full endpoint contract is tested.
        """
        return _auth_service()._scoped_credentials(request, token)

    def _uid(value: str) -> str:
        if not UID_RE.fullmatch(value):
            raise HTTPException(status_code=422, detail="Invalid IMAP UID")
        return value

    def _client_ip(request: Request) -> str:
        # Only trust the direct peer. Trusted proxy forwarding is configured at the
        # edge rather than accepting spoofable X-Forwarded-For values here.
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
        if not value or value in {".", ".."}:
            return "attachment.bin"
        return value[:180]

    def _mailbox_transport(db: Session, address: str) -> dict:
        mailbox = db.scalar(
            select(Mailbox).where(
                Mailbox.address == address.lower(),
                Mailbox.status == MailboxStatus.active,
            )
        )
        if mailbox is None or mailbox.storage_type != MailboxStorageType.external:
            return {
                "imap_host": settings.webmail_imap_host,
                "imap_port": settings.webmail_imap_port,
                "smtp_host": settings.webmail_smtp_host,
                "smtp_port": settings.webmail_smtp_port,
            }
        if mailbox.mail_node_id is None:
            raise HTTPException(
                status_code=503, detail="Mailbox storage node is not assigned"
            )
        node = db.scalar(
            select(MailNode).where(
                MailNode.id == mailbox.mail_node_id,
                MailNode.status == "active",
                (MailNode.tenant_id.is_(None))
                | (MailNode.tenant_id == mailbox.tenant_id),
            )
        )
        if node is None:
            raise HTTPException(
                status_code=503, detail="Mailbox storage node is unavailable"
            )
        return {
            "imap_host": node.hostname,
            "imap_port": 993,
            "smtp_host": node.hostname,
            "smtp_port": 587,
        }

    def _authenticate_mailbox(
        payload: WebmailLogin, request: Request, db: Session
    ) -> str:
        return _auth_service()._authenticate_mailbox(payload, request, db)

    @router.post("/session")
    def login(
        payload: WebmailLogin,
        request: Request,
        response: Response,
        db: Session = Depends(get_db),
    ):
        return _auth_service().login(payload, request, response, db)

    # Separate browser registry for explicitly scoped multi-account requests.
    ACCOUNT_COOKIE = accounts_auth.ACCOUNT_COOKIE

    def _account_request_guard(request: Request) -> None:
        return _auth_service()._account_request_guard(request)

    @router.post("/accounts", status_code=201)
    def _add_account(
        payload: WebmailLogin,
        request: Request,
        response: Response,
        db: Session = Depends(get_db),
    ):
        return _auth_service()._add_account(payload, request, response, db)

    @router.get("/accounts")
    def _list_accounts(request: Request, response: Response):
        return _auth_service()._list_accounts(request, response)

    @router.delete("/accounts/{account_id}")
    def _remove_account(account_id: str, request: Request):
        return _auth_service()._remove_account(account_id, request)

    @router.delete("/accounts")
    def _remove_all_accounts(request: Request, response: Response):
        return _auth_service()._remove_all_accounts(request, response)

    @router.get("/session")
    def session(
        request: Request,
        token: Annotated[
            str | None, Cookie(alias=settings.webmail_session_cookie_name)
        ] = None,
    ):
        return _auth_service().session(request, token)

    @router.delete("/session", status_code=204)
    def logout(
        request: Request,
        response: Response,
        token: Annotated[
            str | None, Cookie(alias=settings.webmail_session_cookie_name)
        ] = None,
        db: Session = Depends(get_db),
    ):
        return _auth_service().logout(request, response, token, db)

    class BrowserPush(BaseModel):
        action: str = Field(pattern="^(status|enable|disable)$")
        endpoint: str = Field(default="", max_length=2300)
        address: str = Field(default="", max_length=320)

    @router.post("/browser-push")
    def browser_push(
        request: Request,
        payload: BrowserPush,
        token: Annotated[
            str | None, Cookie(alias=settings.webmail_session_cookie_name)
        ] = None,
    ):
        return imail_push.browser_push(request, payload, token, _credentials)

    if call_authenticate_mailbox is None:
        call_authenticate_mailbox = _authenticate_mailbox
    if call_scoped_credentials is None:
        call_scoped_credentials = _scoped_credentials
    return SimpleNamespace(
        contact_handlers=contact_handlers,
        router=router,
        UID_RE=UID_RE,
        CONTROL_CHARS_RE=CONTROL_CHARS_RE,
        _normalize_webmail_address=_normalize_webmail_address,
        WebmailAddress=WebmailAddress,
        WebmailLogin=WebmailLogin,
        WebmailAttachment=WebmailAttachment,
        WebmailSend=WebmailSend,
        WebmailRichSend=WebmailRichSend,
        WebmailDraft=WebmailDraft,
        WebmailFlags=WebmailFlags,
        WebmailMove=WebmailMove,
        WebmailSignature=WebmailSignature,
        WebmailIdentity=WebmailIdentity,
        MailIntelligenceVerdict=MailIntelligenceVerdict,
        _failure=_failure,
        _auth_service=_auth_service,
        _credentials=_credentials,
        _scoped_credentials=_scoped_credentials,
        _uid=_uid,
        _client_ip=_client_ip,
        _security_event=_security_event,
        _safe_attachment_name=_safe_attachment_name,
        _mailbox_transport=_mailbox_transport,
        _authenticate_mailbox=_authenticate_mailbox,
        login=login,
        ACCOUNT_COOKIE=ACCOUNT_COOKIE,
        _account_request_guard=_account_request_guard,
        _add_account=_add_account,
        _list_accounts=_list_accounts,
        _remove_account=_remove_account,
        _remove_all_accounts=_remove_all_accounts,
        session=session,
        logout=logout,
        BrowserPush=BrowserPush,
        browser_push=browser_push,
    )
