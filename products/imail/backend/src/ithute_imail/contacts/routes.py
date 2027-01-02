"""Contact HTTP routes. The host supplies authenticated mailbox resolution."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Query, Request, Response

from .handlers import ContactHandlers
from .schemas import (
    ExternalContact,
    WebmailBusinessChat,
    WebmailBusinessNote,
    WebmailBusinessPin,
    WebmailBusinessTask,
    WebmailContact,
)
from .store import ContactStore


@dataclass(frozen=True)
class HostedRoutes:
    get_contacts: Callable
    get_business_changes: Callable
    get_business_contacts: Callable
    get_business_conversation: Callable
    pin_business_contact: Callable
    get_business_workspace: Callable
    create_business_note: Callable
    create_business_task: Callable
    get_business_chat: Callable
    create_business_chat: Callable
    put_contact: Callable


def register_hosted_contacts(
    router: APIRouter,
    *,
    contact_handlers: ContactHandlers,
    cookie: str,
    credentials: Callable,
    failure: Callable,
    address_type: type,
    lookup: Callable | None = None,
    history: Callable | None = None,
    shared_contacts: Callable | None = None,
) -> HostedRoutes:
    store = contact_handlers.store
    contacts = lookup or store.contacts
    history = history or contact_handlers.conversation_rows

    @router.get("/contacts")
    def get_contacts(
        request: Request,
        q: str = Query(default="", max_length=255),
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, _ = credentials(request, token)
        try:
            return {"items": contacts(address, q)}
        except store.error as exc:
            raise failure(exc) from exc

    @router.get("/business-changes")
    def get_business_changes(
        request: Request,
        response: Response,
        email: address_type | None = None,
        since: str = Query(default="", max_length=64),
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, _ = credentials(request, token)
        response.headers["Cache-Control"] = "private, no-store"
        try:
            return store.relationship_changes(address, email, since)
        except store.error as exc:
            raise failure(exc) from exc

    @router.get("/business-contacts")
    def get_business_contacts(
        request: Request,
        limit: int = Query(default=12, ge=1, le=50),
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, _ = credentials(request, token)
        try:
            return contact_handlers.business_contacts(address, limit)
        except store.error as exc:
            raise failure(exc) from exc

    @router.get("/business-conversation")
    def get_business_conversation(
        request: Request,
        email: address_type,
        limit: int = Query(default=25, ge=1, le=50),
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, password = credentials(request, token)
        try:
            return contact_handlers.conversation(address, password, email, limit)
        except store.error as exc:
            raise failure(exc) from exc

    @router.put("/business-contacts/pin")
    def pin_business_contact(
        request: Request,
        payload: WebmailBusinessPin,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, _ = credentials(request, token)
        try:
            return store.set_contact_pinned(address, str(payload.email), payload.pinned)
        except store.error as exc:
            raise failure(exc, 422) from exc

    @router.get("/business-workspace")
    def get_business_workspace(
        request: Request,
        email: address_type,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, password = credentials(request, token)
        try:
            rows = history(address, password, email, 50)
            return contact_handlers.workspace(
                address, email, rows, shared=shared_contacts
            )
        except store.error as exc:
            raise failure(exc) from exc

    @router.post("/business-notes", status_code=201)
    def create_business_note(
        request: Request,
        payload: WebmailBusinessNote,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, _ = credentials(request, token)
        try:
            return store.add_relationship_note(
                address, str(payload.email), payload.text
            )
        except store.error as exc:
            raise failure(exc, 422) from exc

    @router.post("/business-tasks", status_code=201)
    def create_business_task(
        request: Request,
        payload: WebmailBusinessTask,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, _ = credentials(request, token)
        try:
            return store.add_relationship_task(
                address, str(payload.email), payload.text, payload.due_at
            )
        except store.error as exc:
            raise failure(exc, 422) from exc

    @router.get("/business-chat")
    def get_business_chat(
        request: Request,
        email: address_type,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, _ = credentials(request, token)
        try:
            return {"items": store.internal_chat_messages(address, email)}
        except store.error as exc:
            raise failure(exc) from exc

    @router.post("/business-chat", status_code=201)
    def create_business_chat(
        request: Request,
        payload: WebmailBusinessChat,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, _ = credentials(request, token)
        try:
            return store.send_internal_chat(address, str(payload.email), payload.text)
        except store.error as exc:
            raise failure(exc, 422) from exc

    @router.post("/contacts", status_code=201)
    def put_contact(
        request: Request,
        payload: WebmailContact,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, _ = credentials(request, token)
        try:
            return store.save_contact(address, str(payload.email), payload.name)
        except store.error as exc:
            raise failure(exc, 422) from exc

    return HostedRoutes(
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
    )


def register_external_contacts(
    router: APIRouter,
    *,
    store: ContactStore,
    cookie: str,
    address_for: Callable,
    failure: Callable,
) -> tuple[Callable, Callable]:
    contacts = store.contacts

    @router.get("/contacts")
    def get_contacts(
        q: str = Query(default="", max_length=255),
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address = address_for(token)
        try:
            return {"items": contacts(address, q)}
        except store.error as exc:
            raise failure(exc) from exc

    @router.post("/contacts", status_code=201)
    def put_contact(
        payload: ExternalContact,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address = address_for(token)
        try:
            return store.save_contact(address, str(payload.email), payload.name)
        except store.error as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    return get_contacts, put_contact
