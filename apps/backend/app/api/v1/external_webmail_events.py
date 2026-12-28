"""Ithute bindings and compatibility exports for iMail."""

import asyncio as asyncio
import json as json

from app.api.v1.external_webmail import EXTERNAL_COOKIE
from app.core.config import settings
from app.services.external_webmail import (
    ExternalWebmailError,
    folder_counts,
    session_config,
)
from app.services.mail_events import POLL_SECONDS
from app.services.mail_workflows import bind_external_events as _bind_events

_bound = _bind_events(
    EXTERNAL_COOKIE=EXTERNAL_COOKIE,
    ExternalWebmailError=ExternalWebmailError,
    POLL_SECONDS=POLL_SECONDS,
    folder_counts=folder_counts,
    session_config=lambda *args, **kwargs: session_config(*args, **kwargs),
    settings=settings,
)
router = _bound.router
_allowed_origin = _bound._allowed_origin
websocket_stream = _bound.websocket_stream
