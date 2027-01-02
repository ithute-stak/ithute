"""Hosted HTTP handlers. Authentication, session persistence and scoring are supplied by the host."""

from typing import Annotated
from urllib.parse import quote
from fastapi import Cookie, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from ..compose.markup import WebmailError


class WebmailFlags(BaseModel):
    seen: bool | None = None
    flagged: bool | None = None
    answered: bool | None = None


class WebmailMove(BaseModel):
    destination: str = Field(min_length=1, max_length=255)


def register_reads(
    router,
    *,
    cookie,
    Session,
    get_db,
    folders,
    folder_counts,
    messages,
    conversation_messages,
    message,
    trusted_sender_registry,
    analyze_with_reputation,
    observe_sender_behavior,
    shadow_score_message,
    scoped_credentials,
    failure,
    parse_uid,
):
    @router.get("/folders")
    def list_folders(
        request: Request, token: Annotated[str | None, Cookie(alias=cookie)] = None
    ):
        address, password = scoped_credentials(request, token)
        try:
            return {"items": folders(address, password)}
        except WebmailError as exc:
            raise failure(exc) from exc

    @router.get("/folder-counts")
    def counts(
        request: Request,
        response: Response,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
        live: bool = False,
    ):
        address, password = scoped_credentials(request, token)
        response.headers["Cache-Control"] = "private, no-store"
        try:
            if live:
                return {
                    "address": address,
                    "items": folder_counts(address, password, discover_contacts=False),
                }
            return {"items": folder_counts(address, password)}
        except WebmailError as exc:
            raise failure(exc) from exc

    @router.get("/messages")
    def list_messages(
        request: Request,
        response: Response,
        live: bool = False,
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0, le=100000),
        q: str = Query(default="", max_length=255),
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, password = scoped_credentials(request, token)
        try:
            response.headers["Cache-Control"] = "private, no-store"
            options = {"live": True} if live else {}
            return {
                **messages(
                    address,
                    password,
                    folder=folder,
                    limit=limit,
                    offset=offset,
                    query=q,
                    **options,
                ),
                "address": address,
            }
        except WebmailError as exc:
            raise failure(exc) from exc

    @router.get("/messages/{uid}/conversation")
    def related_messages(
        request: Request,
        response: Response,
        uid: str,
        folder: str = Query(default="INBOX", pattern="^(INBOX|Sent)$"),
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, password = scoped_credentials(request, token)
        response.headers["Cache-Control"] = "no-store"
        try:
            return conversation_messages(address, password, folder, parse_uid(uid))
        except ValueError as exc:
            raise HTTPException(
                status_code=422, detail="Invalid conversation selection"
            ) from exc
        except WebmailError as exc:
            raise failure(exc) from exc

    @router.get("/messages/{uid}")
    def get_message(
        request: Request,
        uid: str,
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
        db: Session = Depends(get_db),
        rich_mobile: bool = False,
    ):
        address, password = scoped_credentials(request, token)
        try:
            options = {"rich_mobile": True} if rich_mobile else {}
            payload = message(
                address, password, uid=parse_uid(uid), folder=folder, **options
            )
            mailbox, trusted_registry = trusted_sender_registry(db, address)
            intelligence = analyze_with_reputation(
                db,
                mailbox=mailbox,
                address=address,
                payload=payload,
                trusted_registry=trusted_registry,
            )
            behavior = observe_sender_behavior(address, payload)
            if behavior is not None:
                if bool((intelligence.get("trust") or {}).get("verified")):
                    retained = [
                        signal
                        for signal in (behavior.get("signals") or [])
                        if signal.get("signal") != "first_seen_sender"
                    ]
                    score = min(
                        100, sum(int(signal.get("weight") or 0) for signal in retained)
                    )
                    behavior = {
                        **behavior,
                        "score": score,
                        "state": "high"
                        if score >= 50
                        else "elevated"
                        if score >= 25
                        else "watch"
                        if score >= 12
                        else "stable",
                        "signals": retained,
                        "trusted_identity_context": True,
                    }
                intelligence["behavior"] = behavior
            payload["intelligence"] = intelligence
            if mailbox is not None:
                try:
                    shadow = shadow_score_message(
                        db,
                        mailbox=mailbox,
                        message_payload=payload,
                        intelligence=intelligence,
                    )
                    if shadow is not None:
                        payload["intelligence"]["supervised_shadow"] = shadow
                    else:
                        db.commit()
                except Exception:
                    db.rollback()
                    payload["intelligence"]["supervised_shadow"] = {
                        "available": False,
                        "shadow_only": True,
                        "fallback": "ithute-mail-intelligence-v1",
                    }
            return payload
        except WebmailError as exc:
            raise failure(exc) from exc

    return list_folders, counts, list_messages, related_messages, get_message


def register_actions(
    router,
    *,
    cookie,
    set_flags,
    move_message,
    delete_message,
    attachment,
    safe_attachment_name,
    scoped_credentials,
    failure,
    parse_uid,
):
    @router.patch("/messages/{uid}/flags")
    def update_flags(
        request: Request,
        uid: str,
        payload: WebmailFlags,
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, password = scoped_credentials(request, token)
        try:
            return set_flags(
                address,
                password,
                parse_uid(uid),
                folder,
                payload.seen,
                payload.flagged,
                payload.answered,
            )
        except WebmailError as exc:
            raise failure(exc) from exc

    @router.post("/messages/{uid}/move")
    def move(
        request: Request,
        uid: str,
        payload: WebmailMove,
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, password = scoped_credentials(request, token)
        try:
            return move_message(
                address, password, parse_uid(uid), folder, payload.destination
            )
        except WebmailError as exc:
            raise failure(exc, 409) from exc

    @router.delete("/messages/{uid}")
    def remove(
        request: Request,
        uid: str,
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, password = scoped_credentials(request, token)
        try:
            return delete_message(address, password, parse_uid(uid), folder)
        except WebmailError as exc:
            raise failure(exc) from exc

    @router.get("/messages/{uid}/attachments/{index}")
    def download_attachment(
        request: Request,
        uid: str,
        index: int,
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, password = scoped_credentials(request, token)
        try:
            filename, _content_type, payload = attachment(
                address, password, parse_uid(uid), folder, index
            )
        except WebmailError as exc:
            raise failure(exc) from exc
        safe_name = safe_attachment_name(filename)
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

    return update_flags, move, remove, download_attachment
