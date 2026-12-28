"""Accounts routes. Bind a fresh instance to the supplied infrastructure."""

from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import connected as connected_auth
from ..inbox import unified


def bind(
    *,
    ConnectedMailAccount,
    ConnectedMailError,
    EXTERNAL_COOKIE,
    MailOAuthError,
    MailSnooze,
    Mailbox,
    MailboxStatus,
    annotate_thread,
    begin_oauth,
    config_for_account,
    connected_attachment,
    connected_counts,
    connected_delete,
    connected_folders,
    connected_message,
    connected_messages,
    connected_move,
    connected_save_draft,
    connected_send,
    connected_set_flags,
    connected_test,
    consume_state,
    encrypt_secret,
    exchange_code,
    external_session_config,
    get_db,
    hosted_messages,
    migration_provider_key,
    provider_capabilities,
    provider_detection_payload,
    session_credentials,
    settings,
    call_hosted_identity=None,
    call_account=None,
    encode_credential=None,
):
    router = APIRouter(prefix="/webmail", tags=["webmail-connected-accounts"])
    HOSTED_COOKIE = settings.webmail_session_cookie_name

    class RememberExternal(BaseModel):
        label: str = Field(default="", max_length=255)
        sync_enabled: bool = True

    class AccountUpdate(BaseModel):
        display_name: str | None = Field(default=None, max_length=255)
        sync_enabled: bool | None = None

    class MessageFlags(BaseModel):
        seen: bool | None = None
        flagged: bool | None = None
        answered: bool | None = None

    class MessageMove(BaseModel):
        destination: str = Field(min_length=1, max_length=255)

    class ConnectedAttachmentIn(BaseModel):
        filename: str = Field(min_length=1, max_length=255)
        content_type: str = Field(
            default="application/octet-stream", min_length=1, max_length=255
        )
        content_b64: str = Field(min_length=1, max_length=25_000_000)

    class ConnectedSendIn(BaseModel):
        to: list[EmailStr] = Field(min_length=1, max_length=100)
        cc: list[EmailStr] = Field(default_factory=list, max_length=100)
        bcc: list[EmailStr] = Field(default_factory=list, max_length=100)
        subject: str = Field(default="", max_length=998)
        body_text: str = Field(default="", max_length=2_000_000)
        body_html: str = Field(default="", max_length=2_000_000)
        attachments: list[ConnectedAttachmentIn] = Field(
            default_factory=list, max_length=20
        )
        in_reply_to: str = Field(default="", max_length=998)
        references: str = Field(default="", max_length=4000)

    class ConnectedDraftIn(BaseModel):
        to: list[EmailStr] = Field(default_factory=list, max_length=100)
        cc: list[EmailStr] = Field(default_factory=list, max_length=100)
        subject: str = Field(default="", max_length=998)
        body_text: str = Field(default="", max_length=2_000_000)

    class SnoozeIn(BaseModel):
        source_key: str = Field(default="hosted", min_length=1, max_length=80)
        folder: str = Field(default="INBOX", min_length=1, max_length=255)
        message_uid: str = Field(min_length=1, max_length=128)
        message_id: str = Field(default="", max_length=998)
        connected_account_id: UUID | None = None
        wake_at: datetime

    def _auth_service():
        return connected_auth.ConnectedAccounts(
            ConnectedMailAccount=ConnectedMailAccount,
            IntegrityError=IntegrityError,
            MailOAuthError=MailOAuthError,
            Mailbox=Mailbox,
            MailboxStatus=MailboxStatus,
            failure=_failure,
            begin_oauth=begin_oauth,
            encode_credential=encode_credential,
            config_for_account=config_for_account,
            connected_test=connected_test,
            consume_state=consume_state,
            encrypt_secret=encrypt_secret,
            exchange_code=exchange_code,
            external_session_config=external_session_config,
            migration_provider_key=migration_provider_key,
            provider_capabilities=provider_capabilities,
            provider_detection_payload=provider_detection_payload,
            select=select,
            session_credentials=session_credentials,
            settings=settings,
        )

    def _hosted_identity(token: str | None, db: Session) -> tuple[Mailbox, str]:
        return _auth_service()._hosted_identity(token, db)

    def _account(
        db: Session, mailbox: Mailbox, account_id: UUID
    ) -> ConnectedMailAccount:
        return _auth_service()._account(db, mailbox, account_id)

    def _account_payload(item: ConnectedMailAccount) -> dict:
        return _auth_service()._account_payload(item)

    def _failure(exc: Exception, default: int = 503) -> HTTPException:
        text = str(exc)
        lower = text.lower()
        if "not found" in lower:
            default = 404
        elif (
            "reauth" in lower
            or "authorized again" in lower
            or "authentication" in lower
        ):
            default = 401
        elif "invalid" in lower or "must" in lower:
            default = 422
        return HTTPException(status_code=default, detail=text)

    @router.get("/connected-accounts/capabilities")
    def connected_capabilities(
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        return _auth_service().connected_capabilities(token, db)

    @router.get("/connected-accounts")
    def list_connected_accounts(
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        return _auth_service().list_connected_accounts(token, db)

    @router.post("/connected-accounts/from-external-session", status_code=201)
    def remember_external_session(
        payload: RememberExternal,
        external_token: Annotated[str | None, Cookie(alias=EXTERNAL_COOKIE)] = None,
        hosted_token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        return _auth_service().remember_external_session(
            payload, external_token, hosted_token, db
        )

    @router.patch("/connected-accounts/{account_id}")
    def update_connected_account(
        account_id: UUID,
        payload: AccountUpdate,
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        return _auth_service().update_connected_account(account_id, payload, token, db)

    @router.delete("/connected-accounts/{account_id}", status_code=204)
    def remove_connected_account(
        account_id: UUID,
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        return _auth_service().remove_connected_account(account_id, token, db)

    @router.post("/connected-accounts/{account_id}/verify")
    def verify_connected_account(
        account_id: UUID,
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        return _auth_service().verify_connected_account(account_id, token, db)

    @router.get("/connected-accounts/oauth/{provider}/start")
    def start_connected_oauth(
        provider: str,
        return_to: str = Query(default="/webmail/accounts", max_length=500),
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        return _auth_service().start_connected_oauth(provider, return_to, token, db)

    @router.get("/connected-accounts/oauth/{provider}/callback")
    def connected_oauth_callback(
        provider: str,
        request: Request,
        state: str = Query(default=""),
        code: str = Query(default=""),
        error: str = Query(default=""),
        db: Session = Depends(get_db),
    ):
        return _auth_service().connected_oauth_callback(
            provider, request, state, code, error, db
        )

    def provider_config_key(provider: str) -> str:
        return _auth_service().provider_config_key(provider)

    @router.get("/connected-accounts/{account_id}/folders")
    def account_folders(
        account_id: UUID,
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, _ = call_hosted_identity(token, db)
        item = call_account(db, mailbox, account_id)
        try:
            return {"items": connected_folders(config_for_account(item, db))}
        except ConnectedMailError as exc:
            raise _failure(exc) from exc

    @router.get("/connected-accounts/{account_id}/folder-counts")
    def account_folder_counts(
        account_id: UUID,
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, _ = call_hosted_identity(token, db)
        item = call_account(db, mailbox, account_id)
        try:
            return {"items": connected_counts(config_for_account(item, db))}
        except ConnectedMailError as exc:
            raise _failure(exc) from exc

    @router.get("/connected-accounts/{account_id}/messages")
    def account_messages(
        account_id: UUID,
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0, le=100000),
        q: str = Query(default="", max_length=1000),
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, _ = call_hosted_identity(token, db)
        item = call_account(db, mailbox, account_id)
        try:
            result = connected_messages(
                config_for_account(item, db), folder, limit, offset, q
            )
            result["items"] = [annotate_thread(row) for row in result["items"]]
            return result
        except ConnectedMailError as exc:
            raise _failure(exc) from exc

    @router.get("/connected-accounts/{account_id}/messages/{uid}")
    def account_message(
        account_id: UUID,
        uid: str,
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, _ = call_hosted_identity(token, db)
        item = call_account(db, mailbox, account_id)
        try:
            return annotate_thread(
                connected_message(config_for_account(item, db), uid, folder)
            )
        except ConnectedMailError as exc:
            raise _failure(exc) from exc

    @router.patch("/connected-accounts/{account_id}/messages/{uid}/flags")
    def account_message_flags(
        account_id: UUID,
        uid: str,
        payload: MessageFlags,
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, _ = call_hosted_identity(token, db)
        item = call_account(db, mailbox, account_id)
        try:
            return connected_set_flags(
                config_for_account(item, db),
                uid,
                folder,
                seen=payload.seen,
                flagged=payload.flagged,
                answered=payload.answered,
            )
        except ConnectedMailError as exc:
            raise _failure(exc) from exc

    @router.post("/connected-accounts/{account_id}/messages/{uid}/move")
    def account_message_move(
        account_id: UUID,
        uid: str,
        payload: MessageMove,
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, _ = call_hosted_identity(token, db)
        item = call_account(db, mailbox, account_id)
        try:
            return connected_move(
                config_for_account(item, db), uid, folder, payload.destination
            )
        except ConnectedMailError as exc:
            raise _failure(exc) from exc

    @router.delete("/connected-accounts/{account_id}/messages/{uid}")
    def account_message_delete(
        account_id: UUID,
        uid: str,
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, _ = call_hosted_identity(token, db)
        item = call_account(db, mailbox, account_id)
        try:
            return connected_delete(config_for_account(item, db), uid, folder)
        except ConnectedMailError as exc:
            raise _failure(exc) from exc

    @router.get("/connected-accounts/{account_id}/messages/{uid}/attachments/{index}")
    def account_attachment(
        account_id: UUID,
        uid: str,
        index: int,
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        from fastapi.responses import Response as BinaryResponse

        mailbox, _ = call_hosted_identity(token, db)
        item = call_account(db, mailbox, account_id)
        try:
            filename, content_type, data = connected_attachment(
                config_for_account(item, db), uid, folder, index
            )
        except ConnectedMailError as exc:
            raise _failure(exc) from exc
        return BinaryResponse(
            content=data,
            media_type=content_type or "application/octet-stream",
            headers={
                "Content-Disposition": f'attachment; filename="{filename.replace(chr(34), "_")}"'
            },
        )

    @router.post("/connected-accounts/{account_id}/send")
    def account_send(
        account_id: UUID,
        payload: ConnectedSendIn,
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, _ = call_hosted_identity(token, db)
        item = call_account(db, mailbox, account_id)
        try:
            return connected_send(
                config_for_account(item, db),
                to=[str(x) for x in payload.to],
                cc=[str(x) for x in payload.cc],
                bcc=[str(x) for x in payload.bcc],
                subject=payload.subject,
                body_text=payload.body_text,
                body_html=payload.body_html,
                attachments=[row.model_dump() for row in payload.attachments],
                in_reply_to=payload.in_reply_to,
                references=payload.references,
            )
        except ConnectedMailError as exc:
            raise _failure(exc) from exc

    @router.post("/connected-accounts/{account_id}/drafts")
    def account_draft(
        account_id: UUID,
        payload: ConnectedDraftIn,
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, _ = call_hosted_identity(token, db)
        item = call_account(db, mailbox, account_id)
        try:
            return connected_save_draft(
                config_for_account(item, db),
                to=[str(x) for x in payload.to],
                cc=[str(x) for x in payload.cc],
                subject=payload.subject,
                body_text=payload.body_text,
            )
        except ConnectedMailError as exc:
            raise _failure(exc) from exc

    @router.get("/unified/inbox")
    def unified_inbox(
        q: str = Query(default="", max_length=1000),
        limit: int = Query(default=60, ge=1, le=200),
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, password = call_hosted_identity(token, db)
        accounts = db.scalars(
            select(ConnectedMailAccount).where(
                ConnectedMailAccount.mailbox_id == mailbox.id,
                ConnectedMailAccount.sync_enabled.is_(True),
                ConnectedMailAccount.status.in_(["active", "error"]),
            )
        ).all()

        def snoozed_at(now):
            return {
                (row.source_key, row.folder, row.message_uid)
                for row in db.scalars(
                    select(MailSnooze).where(
                        MailSnooze.mailbox_id == mailbox.id, MailSnooze.wake_at > now
                    )
                ).all()
            }

        return unified.unified_inbox(
            mailbox,
            password,
            accounts,
            q,
            limit,
            hosted_messages=hosted_messages,
            connected_messages=connected_messages,
            resolve_config=lambda account: config_for_account(account, db),
            commit=db.commit,
            snoozed_at=snoozed_at,
        )

    @router.post("/snoozes", status_code=201)
    def snooze_message(
        payload: SnoozeIn,
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, _ = call_hosted_identity(token, db)
        if payload.wake_at <= datetime.now(timezone.utc):
            raise HTTPException(
                status_code=422, detail="Snooze time must be in the future"
            )
        source_key = payload.source_key
        account_id = payload.connected_account_id
        if account_id:
            item = call_account(db, mailbox, account_id)
            source_key = str(item.id)
        elif source_key != "hosted":
            raise HTTPException(
                status_code=422,
                detail="Connected snoozes require a valid connected_account_id",
            )
        existing = db.scalar(
            select(MailSnooze).where(
                MailSnooze.mailbox_id == mailbox.id,
                MailSnooze.source_key == source_key,
                MailSnooze.folder == payload.folder,
                MailSnooze.message_uid == payload.message_uid,
            )
        )
        row = existing or MailSnooze(
            mailbox_id=mailbox.id,
            connected_account_id=account_id,
            source_key=source_key,
            folder=payload.folder,
            message_uid=payload.message_uid,
        )
        row.message_id = payload.message_id or None
        row.wake_at = payload.wake_at
        db.add(row)
        db.commit()
        db.refresh(row)
        return {
            "id": str(row.id),
            "wake_at": row.wake_at.isoformat(),
            "source_key": row.source_key,
        }

    @router.get("/snoozes")
    def list_snoozes(
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, _ = call_hosted_identity(token, db)
        rows = db.scalars(
            select(MailSnooze)
            .where(MailSnooze.mailbox_id == mailbox.id)
            .order_by(MailSnooze.wake_at.asc())
        ).all()
        return {
            "items": [
                {
                    "id": str(row.id),
                    "source_key": row.source_key,
                    "connected_account_id": str(row.connected_account_id)
                    if row.connected_account_id
                    else None,
                    "folder": row.folder,
                    "message_uid": row.message_uid,
                    "message_id": row.message_id,
                    "wake_at": row.wake_at.isoformat(),
                }
                for row in rows
            ]
        }

    @router.delete("/snoozes/{snooze_id}", status_code=204)
    def unsnooze(
        snooze_id: UUID,
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, _ = call_hosted_identity(token, db)
        row = db.get(MailSnooze, snooze_id)
        if row is None or row.mailbox_id != mailbox.id:
            raise HTTPException(status_code=404, detail="Snoozed message not found")
        db.delete(row)
        db.commit()

    if call_account is None:
        call_account = _account
    if call_hosted_identity is None:
        call_hosted_identity = _hosted_identity
    return SimpleNamespace(
        router=router,
        HOSTED_COOKIE=HOSTED_COOKIE,
        RememberExternal=RememberExternal,
        AccountUpdate=AccountUpdate,
        MessageFlags=MessageFlags,
        MessageMove=MessageMove,
        ConnectedAttachmentIn=ConnectedAttachmentIn,
        ConnectedSendIn=ConnectedSendIn,
        ConnectedDraftIn=ConnectedDraftIn,
        SnoozeIn=SnoozeIn,
        _auth_service=_auth_service,
        _hosted_identity=_hosted_identity,
        _account=_account,
        _account_payload=_account_payload,
        _failure=_failure,
        connected_capabilities=connected_capabilities,
        list_connected_accounts=list_connected_accounts,
        remember_external_session=remember_external_session,
        update_connected_account=update_connected_account,
        remove_connected_account=remove_connected_account,
        verify_connected_account=verify_connected_account,
        start_connected_oauth=start_connected_oauth,
        connected_oauth_callback=connected_oauth_callback,
        provider_config_key=provider_config_key,
        account_folders=account_folders,
        account_folder_counts=account_folder_counts,
        account_messages=account_messages,
        account_message=account_message,
        account_message_flags=account_message_flags,
        account_message_move=account_message_move,
        account_message_delete=account_message_delete,
        account_attachment=account_attachment,
        account_send=account_send,
        account_draft=account_draft,
        unified_inbox=unified_inbox,
        snooze_message=snooze_message,
        list_snoozes=list_snoozes,
        unsnooze=unsnooze,
    )
