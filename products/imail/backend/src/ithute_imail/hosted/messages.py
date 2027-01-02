"""Hosted messages. Bind a fresh instance to the supplied infrastructure."""

from types import SimpleNamespace
from typing import Annotated

import httpx
from fastapi import Cookie, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..compose import routes as send_routes
from ..contacts import (
    register_hosted_contacts,
)
from ..drafts import (
    register_hosted_drafts,
)
from ..inbox import routes as inbox_routes
from ..settings import routes


def bind(
    *,
    MailRelationship,
    Mailbox,
    WebmailAddress,
    WebmailDraft,
    WebmailError,
    WebmailRichSend,
    WebmailSend,
    _failure,
    _safe_attachment_name,
    _scoped_credentials,
    _uid,
    appearance,
    attachment,
    contact_handlers,
    contacts,
    decorate_first_contact_html,
    decorate_first_contact_text,
    delete_message,
    display_name,
    get_db,
    imail_archive,
    move_message,
    prepare_first_contact,
    record_successful_send,
    restore_draft,
    retire_sent_draft,
    router,
    sanitize_html,
    save_display_name,
    save_draft,
    save_signature,
    send_message,
    send_rich_message,
    set_flags,
    settings,
    shared_contacts,
    sidebar,
    signature,
    call_business_conversation_rows=None,
):
    update_flags, move, remove, download_attachment = inbox_routes.register_actions(
        router,
        cookie=settings.webmail_session_cookie_name,
        set_flags=lambda *args, **kwargs: set_flags(*args, **kwargs),
        move_message=lambda *args, **kwargs: move_message(*args, **kwargs),
        delete_message=lambda *args, **kwargs: delete_message(*args, **kwargs),
        attachment=lambda *args, **kwargs: attachment(*args, **kwargs),
        safe_attachment_name=lambda *args, **kwargs: _safe_attachment_name(
            *args, **kwargs
        ),
        scoped_credentials=lambda *args, **kwargs: _scoped_credentials(*args, **kwargs),
        failure=lambda *args, **kwargs: _failure(*args, **kwargs),
        parse_uid=lambda *args, **kwargs: _uid(*args, **kwargs),
    )

    reopen_draft, draft = register_hosted_drafts(
        router,
        cookie=settings.webmail_session_cookie_name,
        WebmailDraft=WebmailDraft,
        credentials=lambda *args: _scoped_credentials(*args),
        restore_draft=lambda *args: restore_draft(*args),
        save_draft=lambda *args, **kwargs: save_draft(*args, **kwargs),
        sanitize_html=lambda html: sanitize_html(html),
        WebmailError=WebmailError,
        failure=_failure,
    )

    (
        get_appearance,
        put_appearance,
        get_sidebar,
        put_sidebar,
        get_identity,
        put_identity,
        get_signature,
        put_signature,
    ) = routes.register_hosted(
        router,
        cookie=settings.webmail_session_cookie_name,
        _scoped_credentials=lambda request, token: _scoped_credentials(request, token),
        display_name=display_name,
        appearance=appearance,
        sidebar=sidebar,
        _failure=_failure,
        signature=signature,
        save_signature=save_signature,
        save_display_name=save_display_name,
    )

    def _business_conversation_rows(
        address: str, password: str, email_address: str, limit: int = 50
    ) -> list[dict]:
        return contact_handlers.conversation_rows(
            address, password, email_address, limit
        )

    _contact_routes = register_hosted_contacts(
        router,
        contact_handlers=contact_handlers,
        cookie=settings.webmail_session_cookie_name,
        credentials=lambda request, token: _scoped_credentials(request, token),
        failure=_failure,
        address_type=WebmailAddress,
        lookup=lambda *args: contacts(*args),
        history=lambda *args: call_business_conversation_rows(*args),
        shared_contacts=lambda address: shared_contacts(address),
    )

    # Existing Python callers use these route names directly.
    get_contacts = _contact_routes.get_contacts
    get_business_changes = _contact_routes.get_business_changes
    get_business_contacts = _contact_routes.get_business_contacts
    get_business_conversation = _contact_routes.get_business_conversation
    pin_business_contact = _contact_routes.pin_business_contact
    get_business_workspace = _contact_routes.get_business_workspace
    create_business_note = _contact_routes.create_business_note
    create_business_task = _contact_routes.create_business_task
    get_business_chat = _contact_routes.get_business_chat
    create_business_chat = _contact_routes.create_business_chat
    put_contact = _contact_routes.put_contact

    @router.get("/relationships")
    def mail_relationships(
        request: Request,
        limit: int = Query(default=100, ge=1, le=500),
        token: Annotated[
            str | None, Cookie(alias=settings.webmail_session_cookie_name)
        ] = None,
        db: Session = Depends(get_db),
    ):
        address, _ = _scoped_credentials(request, token)
        mailbox = db.scalar(select(Mailbox).where(Mailbox.address == address.lower()))
        if mailbox is None:
            raise HTTPException(status_code=404, detail="Mailbox not found")
        rows = db.scalars(
            select(MailRelationship)
            .where(MailRelationship.mailbox_id == mailbox.id)
            .order_by(
                MailRelationship.last_sent_at.desc().nullslast(),
                MailRelationship.created_at.desc(),
            )
            .limit(limit)
        ).all()
        return {
            "items": [
                {
                    "peer_address": row.peer_address,
                    "state": row.state,
                    "messages_sent": row.messages_sent,
                    "replies_received": row.replies_received,
                    "first_contact_at": row.first_contact_at.isoformat()
                    if row.first_contact_at
                    else None,
                    "last_sent_at": row.last_sent_at.isoformat()
                    if row.last_sent_at
                    else None,
                    "last_reply_at": row.last_reply_at.isoformat()
                    if row.last_reply_at
                    else None,
                }
                for row in rows
            ]
        }

    compose, compose_rich = send_routes.register_hosted_send(
        router,
        cookie=settings.webmail_session_cookie_name,
        Session=Session,
        get_db=get_db,
        WebmailSend=WebmailSend,
        WebmailRichSend=WebmailRichSend,
        stage_invoices=lambda *args: imail_archive.stage_invoices(*args),
        http_error=httpx.HTTPError,
        scoped_credentials=lambda *args, **kw: _scoped_credentials(*args, **kw),
        prepare_first_contact=lambda *args, **kw: prepare_first_contact(*args, **kw),
        decorate_first_contact_html=lambda *args, **kw: decorate_first_contact_html(
            *args, **kw
        ),
        decorate_first_contact_text=lambda *args, **kw: decorate_first_contact_text(
            *args, **kw
        ),
        send_message=lambda *args, **kw: send_message(*args, **kw),
        send_rich_message=lambda *args, **kw: send_rich_message(*args, **kw),
        record_successful_send=lambda *args, **kw: record_successful_send(*args, **kw),
        retire_sent_draft=lambda *args, **kw: retire_sent_draft(*args, **kw),
        failure=lambda *args, **kw: _failure(*args, **kw),
    )

    if call_business_conversation_rows is None:
        call_business_conversation_rows = _business_conversation_rows
    return SimpleNamespace(
        update_flags=update_flags,
        move=move,
        remove=remove,
        download_attachment=download_attachment,
        reopen_draft=reopen_draft,
        draft=draft,
        get_appearance=get_appearance,
        put_appearance=put_appearance,
        get_sidebar=get_sidebar,
        put_sidebar=put_sidebar,
        get_identity=get_identity,
        put_identity=put_identity,
        get_signature=get_signature,
        put_signature=put_signature,
        _business_conversation_rows=_business_conversation_rows,
        _contact_routes=_contact_routes,
        get_contacts=get_contacts,
        get_business_changes=get_business_changes,
        get_business_contacts=get_business_contacts,
        get_business_conversation=get_business_conversation,
        pin_business_contact=pin_business_contact,
        get_business_workspace=get_business_workspace,
        create_business_note=create_business_note,
        create_business_task=create_business_task,
        get_business_chat=get_business_chat,
        create_business_chat=create_business_chat,
        put_contact=put_contact,
        mail_relationships=mail_relationships,
        compose=compose,
        compose_rich=compose_rich,
    )
