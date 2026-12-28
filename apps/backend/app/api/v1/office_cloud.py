"""Cloud scope is derived from the authenticated session on every operation."""

import json

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.v1.external_webmail import EXTERNAL_COOKIE
from app.api.v1.webmail import _scoped_credentials
from app.core.config import settings
from app.core.security import hash_token
from app.db.session import get_db
from app.services import imail_archive, mail_office
from app.services import office_cloud as store
from app.services.external_webmail import ExternalWebmailError, session_config


def hosted(request: Request, db=Depends(get_db)):
    address, _ = _scoped_credentials(
        request, request.cookies.get(settings.webmail_session_cookie_name)
    )
    return address, hash_token("office:hosted:" + str(imail_archive.owner(db, address)))


def external(request: Request):
    if (
        "x-imail-account-id" in request.headers
        or "x-imail-account-request" in request.headers
    ):
        raise HTTPException(403, "Unexpected account selector")
    try:
        cfg = session_config(request.cookies.get(EXTERNAL_COOKIE, ""))
    except ExternalWebmailError as exc:
        raise HTTPException(401, "Mailbox unavailable") from exc
    # An external account can use a custom IMAP server. Address alone is not an identity.
    identity = [
        cfg.address.lower(),
        cfg.imap_host.lower(),
        cfg.imap_port,
        cfg.imap_security,
        cfg.username,
    ]
    return cfg.address, hash_token("office:external:" + json.dumps(identity))


def endpoints(prefix, resolve):
    return mail_office.endpoints(prefix, resolve, get_db=get_db, store=store.repository)


router = APIRouter()
router.include_router(endpoints("/webmail/office", hosted))
router.include_router(endpoints("/webmail/external/office", external))
