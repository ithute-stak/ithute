"""External aliases. Bind a fresh instance to the supplied infrastructure."""

from types import SimpleNamespace
from typing import Annotated

from fastapi import APIRouter, Cookie


def bind(*, EXTERNAL_COOKIE, RichDraft, RichSend, save_rich_draft, send_rich):
    router = APIRouter(prefix="/webmail/external", tags=["external-webmail-rich"])

    @router.post("/send", status_code=202)
    def send_alias(
        payload: RichSend,
        token: Annotated[str | None, Cookie(alias=EXTERNAL_COOKIE)] = None,
    ):
        return send_rich(payload, token)

    @router.post("/drafts", status_code=201)
    def draft_alias(
        payload: RichDraft,
        token: Annotated[str | None, Cookie(alias=EXTERNAL_COOKIE)] = None,
    ):
        return save_rich_draft(payload, token)

    return SimpleNamespace(
        router=router,
        send_alias=send_alias,
        draft_alias=draft_alias,
    )
