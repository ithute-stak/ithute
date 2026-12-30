"""Bind product routes to hosted mail, without enterprise database integrations."""

import asyncio
import json
import re
import ssl
from functools import partial
from uuid import UUID

from fastapi import HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, EmailStr, Field, model_validator
from redis import RedisError

from .. import contacts, drafts
from ..compose import hosted as delivery
from ..compose import markup
from ..compose import routes as sending
from ..errors import WebmailError
from ..inbox import hosted, routes, sync
from ..notifications import events
from ..productivity import followups
from ..settings import preferences, storage
from ..settings import routes as settings
from .rendering import renderer


class Attachment(BaseModel):
    invoice_ticket: None = None
    invoice_id: None = None
    filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(
        default="application/octet-stream", min_length=1, max_length=255
    )
    content_b64: str = Field(min_length=1, max_length=25_000_000)


class TrackedAttachment(Attachment):
    invoice_ticket: str | None = Field(default=None, min_length=1, max_length=600000)
    invoice_id: UUID | None = None
    invoice_revision: int = Field(default=0, ge=0, lt=2147483647)

    @model_validator(mode="after")
    def verify_tracking(self):
        if (self.invoice_id or self.invoice_revision) and not self.invoice_ticket:
            raise ValueError("Invoice ticket required")
        return self


class NoOrganisationPolicy:
    def public_dict(self):
        return {}


def failure(exc, status=503):
    if "not found" in str(exc).lower():
        status = 404
    return HTTPException(status, str(exc))


def uid(value):
    if not re.fullmatch("[0-9]+", value):
        raise HTTPException(422, "Invalid IMAP UID")
    return value


def register(
    router,
    cfg,
    redis,
    imap,
    close,
    sessions,
    cookie,
    credentials,
    mailbox_key,
    *,
    runtime=None,
    business=None,
):
    publish = (
        runtime.publish
        if runtime
        else partial(events.publish_mail_event, cfg.redis_url)
    )

    def changed(address, reason):
        publish(address, "mailbox.changed", {"reason": reason})

    signature = storage.SignatureStore(redis)
    settings.register_hosted(
        router,
        cookie=cookie,
        appearance=partial(preferences.appearance, redis),
        sidebar=partial(preferences.sidebar, redis),
        signature=signature.signature,
        save_signature=signature.save_signature,
        save_display_name=sessions.save_display_name,
        display_name=sessions.display_name,
        _failure=failure,
        _scoped_credentials=credentials,
    )
    followups.register(router, cookie=cookie, mailbox_key=mailbox_key, redis=redis)
    people = contacts.ContactStore(redis, WebmailError)
    common = {
        "imap": imap,
        "close_imap": close,
        "select": hosted._select,
        "fetch_raw": hosted._fetch_raw,
        "ensure_folder": hosted._ensure_folder,
        "publish_mailbox_change": changed,
    }
    mail = hosted.HostedMailbox(
        **common,
        message_json=renderer._message_json,
        peek_page=sync._peek_page,
        batch_page_reads=True,
        live_inbox_page=sync.PageSync(sync._peek_page)._live_inbox_page,
        mailbox_totals=sync.mailbox_totals,
    )
    access = {"cookie": cookie, "scoped_credentials": credentials, "failure": failure}
    no_database = {"Session": object, "get_db": lambda: None}
    routes.register_reads(
        router,
        **access,
        **no_database,
        folders=mail.folders,
        folder_counts=sync.FolderCounts(
            imap, people._scan_contact_folder
        ).folder_counts,
        messages=mail.messages,
        conversation_messages=mail.conversation_messages,
        message=mail.message,
        trusted_sender_registry=lambda *_: (None, []),
        analyze_with_reputation=lambda *a, **kw: {"state": "unavailable"},
        observe_sender_behavior=lambda *_: None,
        shadow_score_message=None,
        parse_uid=uid,
    )
    routes.register_actions(
        router,
        **access,
        set_flags=mail.set_flags,
        move_message=mail.move_message,
        delete_message=mail.delete_message,
        attachment=mail.attachment,
        safe_attachment_name=lambda name: re.sub(r'[\x00-\x1f\x7f/\\"]', "_", name),
        parse_uid=uid,
    )
    contacts.register_hosted_contacts(
        router,
        contact_handlers=contacts.ContactHandlers(people, mail.folders, mail.messages),
        cookie=cookie,
        credentials=credentials,
        failure=failure,
        address_type=EmailStr,
    )
    draft = drafts.DraftService(
        **common,
        error=WebmailError,
        redis=redis,
        draft_replacement_lock=drafts.locking.draft_replacement_lock,
        sanitize_html=markup.sanitize_html,
        sender_header=sessions.sender_header,
    )
    drafts.register_hosted_drafts(
        router,
        cookie=cookie,
        WebmailDraft=drafts.make_draft_model(EmailStr, Attachment),
        credentials=credentials,
        restore_draft=draft.restore_draft,
        save_draft=draft.save_draft,
        sanitize_html=markup.sanitize_html,
        WebmailError=WebmailError,
        failure=failure,
    )
    plain, rich = sending.send_models(EmailStr, Attachment)
    if business:
        _, rich = sending.send_models(EmailStr, TrackedAttachment)
    smtp = {
        "timeout": lambda: cfg.webmail_transport_timeout_seconds,
        "imap": imap,
        "ensure_folder": hosted._ensure_folder,
        "tls_context": ssl.create_default_context,
        "sender_header": sessions.sender_header,
        "append_sent": partial(delivery.append_sent, publish),
    }
    sender = delivery.PlainSender(
        **smtp, mail_transport=sessions._mail_transport, close_imap=close
    )
    rich_sender = delivery.RichSender(
        **smtp,
        smtp_endpoint=lambda: (cfg.webmail_smtp_host, cfg.webmail_smtp_port),
        signature=signature.signature,
        learn_contacts_from_headers=people.learn_contacts_from_headers,
    )
    sending.register_hosted_send(
        router,
        **access,
        Session=object,
        get_db=business.database.get_db if business else no_database["get_db"],
        WebmailSend=plain,
        WebmailRichSend=rich,
        stage_invoices=business.store.stage_invoices if business else None,
        http_error=HTTPException,
        prepare_first_contact=business.prepare
        if business
        else lambda *a, **kw: (None, NoOrganisationPolicy()),
        decorate_first_contact_html=lambda value, _: value,
        decorate_first_contact_text=lambda value, _: value,
        send_message=sender.send_message,
        send_rich_message=rich_sender.send_rich_message,
        record_successful_send=lambda *a, **kw: None,
        retire_sent_draft=draft.retire_sent_draft,
    )

    if runtime is not None:
        runtime.send = rich_sender.send_rich_message
        runtime.retire = draft.retire_sent_draft
        return mail

    @router.get("/events/stream")
    def stream(request: Request):
        token = request.cookies.get(cookie)
        address, password = credentials(request, token)

        async def frames():
            feed = events.MailEventStream(
                address,
                redis_url=cfg.redis_url,
                counts=partial(events.mailbox_counts, imap),
            )
            cursor = request.headers.get("last-event-id", "$")
            if not re.fullmatch(r"[0-9]+-[0-9]+", cursor):
                cursor = "$"
            try:
                if cursor == "$":
                    tail = await feed.client.xrevrange(
                        events.stream_key(address), count=1
                    )
                    cursor = tail[0][0] if tail else "0-0"
                yield 'event: ready\ndata: {"type":"ready"}\n\n'
                while not await request.is_disconnected():
                    # Keep XREAD below the Redis client's five-second socket timeout.
                    rows = await feed.read(
                        cursor, min(4000, events.POLL_SECONDS * 1000)
                    )
                    try:
                        if await asyncio.to_thread(credentials, request, token) != (
                            address,
                            password,
                        ):
                            return
                    except HTTPException:
                        return
                    if not rows and (change := await feed.probe_mailbox(password)):
                        rows = [change]
                    for row in rows:
                        cursor = row["id"]
                        yield f"id: {cursor}\nevent: {row['type']}\ndata: {json.dumps(row)}\n\n"
                    if not rows:
                        yield ": keepalive\n\n"
            except RedisError:
                yield 'event: degraded\ndata: {"type":"degraded"}\n\n'
            finally:
                await feed.close()

        return StreamingResponse(
            frames(),
            media_type="text/event-stream",
            headers={"X-Accel-Buffering": "no"},
        )

    return mail
