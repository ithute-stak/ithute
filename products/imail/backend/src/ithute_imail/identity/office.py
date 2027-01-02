"""Resolve the owner on iMail's side. Office only receives an address and an opaque scope."""

import json
from typing import Protocol

from fastapi import APIRouter, HTTPException, Request

from ..inbox.providers import ExternalWebmailError
from ..standalone.runtime import digest
from .sessions import COOKIE


class Office(Protocol):
    def ready(self) -> None: ...
    def close(self) -> None: ...
    def routes(self, prefix, identity) -> APIRouter: ...


def install(api, office: Office, database, sessions, external_sessions, *, availability=None):
    def hosted(request: Request):
        address, _ = sessions.resolve(request, request.cookies.get(COOKIE))
        identity = sessions.identities.active(address)
        if identity is None:
            raise HTTPException(401, "Mailbox unavailable")
        with database.mailbox(identity.tenant_id, identity.id) as repository:
            owner = repository.office_owner(digest)
        if availability is not None:
            availability.require()
        return address, owner

    def external(request: Request):
        try:
            cfg = external_sessions.session_config(
                request.cookies.get(COOKIE + "_external", "")
            )
        except ExternalWebmailError as exc:
            raise HTTPException(401, "Mailbox unavailable") from exc
        identity = [
            cfg.address.lower(),
            cfg.imap_host.lower(),
            cfg.imap_port,
            cfg.imap_security,
            cfg.username,
        ]
        owner = digest("office:external:" + json.dumps(identity))
        if availability is not None:
            availability.require()
        return cfg.address, owner

    api.include_router(office.routes("/webmail/office", hosted))
    api.include_router(office.routes("/webmail/external/office", external))
