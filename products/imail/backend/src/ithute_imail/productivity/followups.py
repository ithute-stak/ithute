"""Productivity followups. Bind a fresh instance to the supplied infrastructure."""

import json
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Cookie, HTTPException
from pydantic import BaseModel, EmailStr, Field

from ..settings import personalisation


def bind(*, WebmailError, _redis, hash_token, session_credentials, settings):
    def _mailbox_key(token: str | None) -> str:
        try:
            address, _ = session_credentials(token or "")
        except WebmailError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        return hash_token(address.lower())

    return register(
        APIRouter(prefix="/webmail", tags=["webmail-compose-tools"]),
        cookie=settings.webmail_session_cookie_name,
        mailbox_key=_mailbox_key,
        redis=_redis,
    )


def register(router, *, cookie, mailbox_key, redis):
    HOSTED_COOKIE = cookie
    _redis = redis
    _mailbox_key = mailbox_key
    ComposeTemplateIn = personalisation.ComposeTemplateIn
    ComposeSignatureIn = personalisation.ComposeSignatureIn

    class FollowUpIn(BaseModel):
        recipient: EmailStr
        subject: str = Field(default="", max_length=998)
        remind_at: datetime
        source_key: str = Field(default="hosted", min_length=1, max_length=80)
        scheduled_mail_id: str = Field(default="", max_length=80)

    _hash_key = personalisation.hash_key
    _decode_rows = personalisation.decode_rows

    def _put(owner: str, collection: str, row_id: str, payload: dict) -> dict:
        return personalisation.put(_redis, owner, collection, row_id, payload)

    def _remove(owner: str, collection: str, row_id: str) -> None:
        personalisation.remove(_redis, owner, collection, row_id)

    (
        list_templates,
        create_template,
        update_template,
        delete_template,
        list_signatures,
        create_signature,
        update_signature,
        delete_signature,
    ) = personalisation.register(
        router,
        cookie=HOSTED_COOKIE,
        mailbox_key=lambda token: _mailbox_key(token),
        redis=lambda: _redis(),
    )

    @router.get("/follow-ups")
    def list_follow_ups(
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
    ):
        owner = _mailbox_key(token)
        rows = _decode_rows(_redis().hgetall(_hash_key(owner, "follow-ups")))
        rows.sort(key=lambda row: str(row.get("remind_at") or ""))
        now = datetime.now(timezone.utc)
        for row in rows:
            try:
                parsed = datetime.fromisoformat(str(row.get("remind_at") or ""))
                row["due"] = parsed <= now
            except ValueError:
                row["due"] = False
        return {"items": rows}

    @router.post("/follow-ups", status_code=201)
    def create_follow_up(
        payload: FollowUpIn,
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
    ):
        owner = _mailbox_key(token)
        remind_at = payload.remind_at
        if remind_at.tzinfo is None:
            raise HTTPException(
                status_code=422, detail="remind_at must include a timezone"
            )
        if remind_at <= datetime.now(timezone.utc):
            raise HTTPException(
                status_code=422, detail="Follow-up reminder must be in the future"
            )
        row_id = str(uuid4())
        row = payload.model_dump(mode="json")
        row["recipient"] = str(payload.recipient)
        row["status"] = "pending"
        row["created_at"] = datetime.now(timezone.utc).isoformat()
        return _put(owner, "follow-ups", row_id, row)

    @router.post("/follow-ups/{follow_up_id}/complete")
    def complete_follow_up(
        follow_up_id: str,
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
    ):
        owner = _mailbox_key(token)
        store = _redis()
        key = _hash_key(owner, "follow-ups")
        value = store.hget(key, follow_up_id)
        if value is None:
            raise HTTPException(status_code=404, detail="Follow-up reminder not found")
        text = value.decode() if isinstance(value, bytes) else str(value)
        row = json.loads(text)
        row["status"] = "complete"
        row["completed_at"] = datetime.now(timezone.utc).isoformat()
        return _put(owner, "follow-ups", follow_up_id, row)

    @router.delete("/follow-ups/{follow_up_id}", status_code=204)
    def delete_follow_up(
        follow_up_id: str,
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
    ):
        _remove(_mailbox_key(token), "follow-ups", follow_up_id)

    return SimpleNamespace(
        router=router,
        HOSTED_COOKIE=HOSTED_COOKIE,
        ComposeTemplateIn=ComposeTemplateIn,
        ComposeSignatureIn=ComposeSignatureIn,
        FollowUpIn=FollowUpIn,
        _mailbox_key=_mailbox_key,
        _hash_key=_hash_key,
        _decode_rows=_decode_rows,
        _put=_put,
        _remove=_remove,
        list_templates=list_templates,
        create_template=create_template,
        update_template=update_template,
        delete_template=delete_template,
        list_signatures=list_signatures,
        create_signature=create_signature,
        update_signature=update_signature,
        delete_signature=delete_signature,
        list_follow_ups=list_follow_ups,
        create_follow_up=create_follow_up,
        complete_follow_up=complete_follow_up,
        delete_follow_up=delete_follow_up,
    )
