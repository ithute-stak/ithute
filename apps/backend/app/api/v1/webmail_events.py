"""Ithute bindings and compatibility exports for iMail."""

import asyncio as asyncio
import json as json
import re as re

import redis as redis
from fastapi import HTTPException as HTTPException
from fastapi import Request as Request

from app.core.config import settings
from app.services.inbox_watch import watch_inbox
from app.services.mail_events import POLL_SECONDS, MailEventStream, stream_key
from app.services.mail_workflows import bind_notifications_stream as _bind_stream
from app.services.webmail import WebmailError, session_credentials
from app.services.webmail_polish import touch_presence

_bound = _bind_stream(
    MailEventStream=MailEventStream,
    POLL_SECONDS=POLL_SECONDS,
    WebmailError=WebmailError,
    session_credentials=session_credentials,
    settings=settings,
    stream_key=stream_key,
    touch_presence=touch_presence,
    watch_inbox=watch_inbox,
)
router = _bound.router
EVENT_ID_RE = _bound.EVENT_ID_RE
_credentials = _bound._credentials
_event_cursor = _bound._event_cursor
_sse = _bound._sse
_allowed_websocket_origin = _bound._allowed_websocket_origin
sse_stream = _bound.sse_stream
websocket_stream = _bound.websocket_stream
