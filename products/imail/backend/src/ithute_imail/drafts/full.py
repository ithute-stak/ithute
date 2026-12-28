"""Drafts full. Bind a fresh instance to the supplied infrastructure."""

from types import SimpleNamespace

from fastapi import APIRouter

from ..drafts import rich


def bind(
    *,
    EXTERNAL_COOKIE,
    ExternalWebmailError,
    WebmailError,
    _attachment_payloads,
    _ensure_folder,
    _imap,
    external_attachment_rows,
    external_ensure_folder,
    external_folder_for,
    external_folder_names,
    external_imap,
    external_sender_header,
    sender_header,
    session_config,
    session_credentials,
    settings,
):
    router = APIRouter(tags=["webmail-drafts"])

    DraftAttachment = rich.DraftAttachment
    FullDraft = rich.FullDraft
    _headers = rich._headers
    _payload = rich._payload

    save_internal_full_draft, save_external_full_draft = rich.register_rich_drafts(
        router,
        cookie=settings.webmail_session_cookie_name,
        EXTERNAL_COOKIE=EXTERNAL_COOKIE,
        session_credentials=lambda *args: session_credentials(*args),
        sender_header=lambda *args: sender_header(*args),
        _attachment_payloads=lambda *args: _attachment_payloads(*args),
        _imap=lambda *args: _imap(*args),
        _ensure_folder=lambda *args: _ensure_folder(*args),
        WebmailError=WebmailError,
        session_config=lambda *args: session_config(*args),
        external_sender_header=lambda *args: external_sender_header(*args),
        external_attachment_rows=lambda *args: external_attachment_rows(*args),
        external_imap=lambda *args: external_imap(*args),
        external_folder_names=lambda *args: external_folder_names(*args),
        external_folder_for=lambda *args: external_folder_for(*args),
        external_ensure_folder=lambda *args: external_ensure_folder(*args),
        ExternalWebmailError=ExternalWebmailError,
    )

    return SimpleNamespace(
        router=router,
        DraftAttachment=DraftAttachment,
        FullDraft=FullDraft,
        _headers=_headers,
        _payload=_payload,
        save_internal_full_draft=save_internal_full_draft,
        save_external_full_draft=save_external_full_draft,
    )
