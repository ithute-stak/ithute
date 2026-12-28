"""Hosted submission routes. The host binds its session, contacts and invoice services."""

from typing import Annotated
from fastapi import Cookie, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from ..drafts import WebmailDraftVersion
from .markup import WebmailError


def send_models(WebmailAddress, WebmailAttachment):
    class WebmailSend(BaseModel):
        to: list[WebmailAddress] = Field(min_length=1, max_length=100)
        cc: list[WebmailAddress] = Field(default_factory=list, max_length=100)
        bcc: list[WebmailAddress] = Field(default_factory=list, max_length=100)
        subject: str = Field(default="", max_length=998)
        body_text: str = Field(default="", max_length=2_000_000)
        attachments: list[WebmailAttachment] = Field(
            default_factory=list, max_length=20
        )
        in_reply_to: str = Field(default="", max_length=998)
        references: str = Field(default="", max_length=4000)
        request_read_receipt: bool = False

    class WebmailRichSend(BaseModel):
        draft_version: WebmailDraftVersion | None = None
        to: list[WebmailAddress] = Field(min_length=1, max_length=100)
        cc: list[WebmailAddress] = Field(default_factory=list, max_length=100)
        bcc: list[WebmailAddress] = Field(default_factory=list, max_length=100)
        subject: str = Field(default="", max_length=998)
        body_text: str = Field(default="", max_length=2_000_000)
        body_html: str = Field(default="", max_length=2_000_000)
        signature_html: str = Field(default="", max_length=20000)
        attachments: list[WebmailAttachment] = Field(
            default_factory=list, max_length=20
        )
        in_reply_to: str = Field(default="", max_length=998)
        references: str = Field(default="", max_length=4000)
        request_read_receipt: bool = False

    return WebmailSend, WebmailRichSend


def register_hosted_send(
    router,
    *,
    cookie,
    Session,
    get_db,
    WebmailSend,
    WebmailRichSend,
    stage_invoices,
    http_error,
    scoped_credentials,
    prepare_first_contact,
    decorate_first_contact_html,
    decorate_first_contact_text,
    send_message,
    send_rich_message,
    record_successful_send,
    retire_sent_draft,
    failure,
):
    @router.post("/send", status_code=202)
    def compose(
        request: Request,
        payload: WebmailSend,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
        db: Session = Depends(get_db),
    ):
        address, password = scoped_credentials(request, token)
        recipients = [str(value).lower() for value in payload.to]
        cc = [str(value).lower() for value in payload.cc]
        bcc = [str(value).lower() for value in payload.bcc]
        try:
            mailbox, first_contact = prepare_first_contact(
                db,
                sender_address=address,
                visible_recipients=[*recipients, *cc],
                hidden_recipients=bcc,
            )
            body_text = decorate_first_contact_text(payload.body_text, first_contact)
            result = send_message(
                address,
                password,
                recipients,
                cc,
                bcc,
                payload.subject,
                body_text,
                [
                    item.model_dump(include={"filename", "content_type", "content_b64"})
                    for item in payload.attachments
                ],
                payload.in_reply_to,
                payload.references,
                payload.request_read_receipt,
            )
            record_successful_send(
                db, mailbox=mailbox, recipients=[*recipients, *cc, *bcc]
            )
            return {**result, "first_contact": first_contact.public_dict()}
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except WebmailError as exc:
            raise failure(exc) from exc

    @router.post("/send-rich", status_code=202)
    def compose_rich(
        request: Request,
        payload: WebmailRichSend,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
        db: Session = Depends(get_db),
    ):
        address, password = scoped_credentials(request, token)
        to = [str(v).lower() for v in payload.to]
        cc = [str(v).lower() for v in payload.cc]
        bcc = [str(v).lower() for v in payload.bcc]
        staged = []
        try:
            mailbox, first_contact = prepare_first_contact(
                db,
                sender_address=address,
                visible_recipients=[*to, *cc],
                hidden_recipients=bcc,
            )
            files = [item.model_dump(mode="json") for item in payload.attachments]
            if any(item.get("invoice_ticket") for item in files):
                try:
                    staged = stage_invoices(db, mailbox.id, address, files)
                except (
                    ValueError,
                    KeyError,
                    HTTPException,
                    RuntimeError,
                    http_error,
                ) as exc:
                    db.rollback()
                    raise HTTPException(
                        412,
                        "Check invoice reference, saved version, approval and total",
                    ) from exc
            result = send_rich_message(
                address,
                password,
                to,
                cc,
                bcc,
                payload.subject,
                decorate_first_contact_text(payload.body_text, first_contact),
                decorate_first_contact_html(payload.body_html, first_contact),
                payload.signature_html,
                [
                    {k: item[k] for k in ("filename", "content_type", "content_b64")}
                    for item in files
                ],
                payload.in_reply_to,
                payload.references,
                payload.request_read_receipt,
            )
            if staged:
                if result.get("sent") is not True:
                    db.rollback()
                    return result
                try:
                    db.commit()
                    result["tracked_invoices"] = staged
                except Exception:
                    db.rollback()
                    result["tracking_unconfirmed"] = True
            try:
                record_successful_send(db, mailbox=mailbox, recipients=[*to, *cc, *bcc])
            except Exception:
                if not staged:
                    raise
                db.rollback()
            version = payload.draft_version
            if version is not None and result.get("sent") is True:
                result["draft_retired"] = retire_sent_draft(
                    address, password, version.uidvalidity, version.uid
                )
            return {**result, "first_contact": first_contact.public_dict()}
        except ValueError as exc:
            if staged:
                db.rollback()
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except WebmailError as exc:
            if staged:
                db.rollback()
            raise failure(exc) from exc

    return compose, compose_rich
