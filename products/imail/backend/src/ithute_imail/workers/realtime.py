"""Mailbox-local watches; Redis carries invalidations and counts, never message pages."""

import asyncio
from functools import partial

from fastapi import WebSocket
from sqlalchemy.exc import SQLAlchemyError

from ..errors import WebmailError
from ..external import events as external_events
from ..inbox import watch
from ..inbox.providers import ExternalWebmailError
from ..notifications import events, stream
from ..standalone.runtime import close


class Realtime:
    def __init__(self, settings, sessions, imap):
        self.settings = settings
        self.sessions = sessions
        self.imap = imap

    def key(self, address):
        identity = self.sessions.identities.active(address)
        if identity is None:
            raise WebmailError("Mailbox unavailable")
        return identity.stamp()

    def publish(self, address, kind, data=None):
        try:
            owner = self.key(address)
        except (WebmailError, SQLAlchemyError):
            return None
        return events.publish_mail_event(self.settings.redis_url, owner, kind, data)

    def feed(self, address):
        owner = self.key(address)
        return events.MailEventStream(
            owner,
            redis_url=self.settings.redis_url,
            counts=lambda _, password: events.mailbox_counts(
                self.imap, address, password
            ),
        )

    def install(self, api, hosted, external, remote):
        from ..identity.sessions import COOKIE

        self.watch = watch.InboxWatch(
            self.imap, close, self.publish, partial(watch.snapshot, hosted._read_page)
        )
        hosted_events = stream.bind(
            MailEventStream=self.feed,
            POLL_SECONDS=min(4, events.POLL_SECONDS),
            WebmailError=WebmailError,
            session_credentials=self.sessions.selected,
            settings=self.settings,
            stream_key=events.stream_key,
            touch_presence=lambda _: None,
            watch_inbox=self.watch.watch_inbox,
            protected=True,
        )
        api.include_router(hosted_events.router)
        provider_events = external_events.bind(
            EXTERNAL_COOKIE=COOKIE + "_external",
            ExternalWebmailError=ExternalWebmailError,
            POLL_SECONDS=events.POLL_SECONDS,
            folder_counts=remote.mailbox.folder_counts,
            session_config=external.session_config,
            settings=self.settings,
            protected=True,
        )
        api.include_router(provider_events.router)


class SocketScope:
    """WebSockets bypass HTTP middleware. Reject selectors and stop idle watchers on disconnect."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "websocket":
            return await self.app(scope, receive, send)
        socket = WebSocket(scope, receive, send)
        if any(
            name in socket.headers
            for name in ("x-imail-account-id", "x-imail-account-request")
        ):
            await socket.close(4403)
            return
        from ..identity.sessions import current_request

        context = current_request.set(socket)
        try:
            # The notification sockets are server-to-client only.
            first = await receive()
            if first["type"] != "websocket.connect":
                return

            async def connect():
                return first

            async def disconnected():
                while (await receive())["type"] != "websocket.disconnect":
                    pass

            handler = asyncio.create_task(self.app(scope, connect, send))
            listener = asyncio.create_task(disconnected())
            try:
                await asyncio.wait(
                    (handler, listener), return_when=asyncio.FIRST_COMPLETED
                )
                if handler.done():
                    await handler
            finally:
                handler.cancel()
                listener.cancel()
                await asyncio.gather(handler, listener, return_exceptions=True)
        finally:
            current_request.reset(context)
