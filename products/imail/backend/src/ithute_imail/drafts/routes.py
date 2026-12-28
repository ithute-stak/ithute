from typing import Annotated

from fastapi import Cookie, HTTPException, Request, Response
from pydantic import BaseModel, Field


class WebmailDraftVersion(BaseModel):
    uidvalidity: int = Field(strict=True, ge=1, le=4294967295)
    uid: int = Field(strict=True, ge=1, le=4294967295)


class DraftSelection(BaseModel):
    uid: int = Field(strict=True, ge=1, le=4294967295)
    message_id: str = Field(min_length=1, max_length=998)


def make_draft_model(WebmailAddress, WebmailAttachment):
    class WebmailDraft(BaseModel):
        previous_version: WebmailDraftVersion | None = None
        to: list[WebmailAddress] = Field(default_factory=list, max_length=100)
        cc: list[WebmailAddress] = Field(default_factory=list, max_length=100)
        subject: str = Field(default="", max_length=998)
        body_text: str = Field(default="", max_length=2_000_000)

        bcc: list[WebmailAddress] = Field(default_factory=list, max_length=100)
        body_html: str = Field(default="", max_length=2_000_000)
        attachments: list[WebmailAttachment] = Field(
            default_factory=list, max_length=20
        )

    return WebmailDraft


def register_hosted_drafts(
    router,
    *,
    cookie,
    WebmailDraft,
    credentials,
    restore_draft,
    save_draft,
    sanitize_html,
    WebmailError,
    failure,
):
    @router.post("/drafts/restore")
    def reopen_draft(
        request: Request,
        response: Response,
        payload: DraftSelection,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, password = credentials(request, token)
        response.headers["Cache-Control"] = "no-store"
        try:
            return restore_draft(address, password, payload.uid, payload.message_id)
        except (ValueError, WebmailError) as exc:
            raise HTTPException(
                status_code=409, detail="Unable to safely edit this draft"
            ) from exc

    @router.post("/drafts", status_code=201)
    def draft(
        request: Request,
        payload: WebmailDraft,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, password = credentials(request, token)
        revision = payload.previous_version
        options = (
            {}
            if revision is None
            else {"previous_version": (revision.uidvalidity, revision.uid)}
        )
        try:
            return save_draft(
                address,
                password,
                [str(value).lower() for value in payload.to],
                [str(value).lower() for value in payload.cc],
                payload.subject,
                payload.body_text,
                bcc=[str(value).lower() for value in payload.bcc],
                body_html=sanitize_html(payload.body_html),
                attachments=[
                    item.model_dump(mode="json", exclude_defaults=True)
                    | {"content_type": item.content_type}
                    for item in payload.attachments
                ],
                **options,
            )
        except WebmailError as exc:
            if revision is not None and str(exc) in {
                "Draft mailbox version changed",
                "Draft replacement target unavailable",
                "Draft is being edited by another session",
            }:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            raise failure(exc) from exc

    return reopen_draft, draft
