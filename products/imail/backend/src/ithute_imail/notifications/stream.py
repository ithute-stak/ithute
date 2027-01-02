"""Notifications stream. Bind a fresh instance to the supplied infrastructure."""

import asyncio
import json
import re
from collections.abc import AsyncIterator
from contextlib import nullcontext
from types import SimpleNamespace
from typing import Annotated
from urllib.parse import urlsplit

import redis
from fastapi import (
    APIRouter,
    Cookie,
    HTTPException,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import StreamingResponse


def bind(
    *,
    MailEventStream,
    POLL_SECONDS,
    WebmailError,
    session_credentials,
    settings,
    stream_key,
    touch_presence,
    watch_inbox,
    protected=False,
):
    router = APIRouter(prefix="/webmail/events", tags=["webmail-events"])
    EVENT_ID_RE = re.compile(r"^(\$|[0-9]+-[0-9]+)$")

    def _credentials(token: str | None) -> tuple[str, str]:
        try:
            return session_credentials(token or "")
        except WebmailError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    async def active(token, address, password):
        if not protected:
            return True
        try:
            return await asyncio.to_thread(_credentials, token) == (address, password)
        except HTTPException:
            return False

    def _event_cursor(value: str | None) -> str:
        requested = (value or "$").strip() or "$"
        return requested if EVENT_ID_RE.fullmatch(requested) else "$"

    def _sse(event: dict) -> str:
        return "\n".join(
            [
                f"id: {event['id']}",
                f"event: {event['type']}",
                f"data: {json.dumps(event, separators=(',', ':'), ensure_ascii=False)}",
                "",
                "",
            ]
        )

    def _allowed_websocket_origin(websocket: WebSocket) -> bool:
        origin = websocket.headers.get("origin")
        if not origin:
            return True
        expected = urlsplit(settings.frontend_url)
        actual = urlsplit(origin)
        return (
            actual.scheme.lower() == expected.scheme.lower()
            and actual.netloc.lower() == expected.netloc.lower()
        )

    @router.get("/stream")
    async def sse_stream(
        request: Request,
        pages: bool = False,
        token: Annotated[
            str | None, Cookie(alias=settings.webmail_session_cookie_name)
        ] = None,
        sent: bool = False,
    ):
        address, password = await asyncio.to_thread(_credentials, token)
        last_id = _event_cursor(request.headers.get("last-event-id"))

        async def events() -> AsyncIterator[str]:
            with watch_inbox(address, password, pages=pages, sent=sent) as queue:
                if queue is None:
                    async for frame in frames():
                        yield frame
                    return
                hints = frames()
                hint = asyncio.create_task(anext(hints))
                page = asyncio.create_task(queue.get())
                try:
                    while True:
                        done, _ = await asyncio.wait(
                            (hint, page), return_when=asyncio.FIRST_COMPLETED
                        )
                        if page in done:
                            data = page.result()
                            if data is None:
                                yield "event: degraded\ndata: {}\n\n"
                            else:
                                # A stream can outlive its cookie. Recheck before
                                # sending any private data, even on a shared watch.
                                try:
                                    active = await asyncio.to_thread(
                                        _credentials, token
                                    )
                                except HTTPException:
                                    return
                                if active != (address, password):
                                    return
                                event_name = "sent.page" if sent else "inbox.page"
                                yield f"event: {event_name}\ndata: {data}\n\n"
                            page = asyncio.create_task(queue.get())
                        if hint in done:
                            try:
                                frame = hint.result()
                            except StopAsyncIteration:
                                return
                            if "\nevent: inbox.changed\n" not in frame:
                                yield frame
                            hint = asyncio.create_task(anext(hints))
                finally:
                    hint.cancel()
                    page.cancel()
                    await asyncio.gather(hint, page, return_exceptions=True)
                    await hints.aclose()

        async def frames() -> AsyncIterator[str]:
            stream = (
                await asyncio.to_thread(MailEventStream, address)
                if protected
                else MailEventStream(address)
            )
            cursor = last_id
            try:
                # Pin the initial tail once so hints between XREAD calls are retained.
                if cursor == "$":
                    try:
                        tail = await stream.client.xrevrange(
                            stream_key(stream.address if protected else address),
                            count=1,
                        )
                        cursor = tail[0][0] if tail else "0-0"
                    except redis.RedisError:
                        pass
                await asyncio.to_thread(touch_presence, address)
                yield 'event: ready\ndata: {"type":"ready"}\n\n'
                while not await request.is_disconnected():
                    await asyncio.to_thread(touch_presence, address)
                    try:
                        rows = await stream.read(cursor, POLL_SECONDS * 1000)
                    except redis.RedisError:
                        yield 'event: degraded\ndata: {"type":"degraded","reason":"event-store-unavailable"}\n\n'
                        await asyncio.sleep(POLL_SECONDS)
                        continue
                    if not await active(token, address, password):
                        return
                    if rows:
                        for event in rows:
                            cursor = event["id"]
                            yield _sse(event)
                        continue

                    change = await stream.probe_mailbox(password)
                    if change:
                        if not await active(token, address, password):
                            return
                        cursor = change["id"]
                        yield _sse(change)
                    else:
                        yield ": keepalive\n\n"
            finally:
                await stream.close()

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "private, no-store, no-transform",
                "X-Accel-Buffering": "no",
                "Connection": "keep-alive",
            },
        )

    @router.websocket("/ws")
    async def websocket_stream(websocket: WebSocket):
        if not _allowed_websocket_origin(websocket):
            await websocket.close(code=4403)
            return
        token = websocket.cookies.get(settings.webmail_session_cookie_name)
        try:
            address, password = await asyncio.to_thread(
                session_credentials, token or ""
            )
        except WebmailError:
            await websocket.close(code=4401)
            return

        await websocket.accept()
        await asyncio.to_thread(touch_presence, address)
        stream = (
            await asyncio.to_thread(MailEventStream, address)
            if protected
            else MailEventStream(address)
        )
        cursor = _event_cursor(websocket.query_params.get("last_event_id"))
        monitor = watch_inbox(address, password) if protected else nullcontext()
        with monitor:
            await socket_events(websocket, stream, cursor, token, address, password)

    async def socket_events(websocket, stream, cursor, token, address, password):
        try:
            if protected and cursor == "$":
                try:
                    tail = await stream.client.xrevrange(
                        stream_key(stream.address), count=1
                    )
                    cursor = tail[0][0] if tail else "0-0"
                except redis.RedisError:
                    pass
            await websocket.send_json({"type": "ready", "cursor": cursor})
            while True:
                await asyncio.to_thread(touch_presence, address)
                try:
                    rows = await stream.read(cursor, POLL_SECONDS * 1000)
                except redis.RedisError:
                    await websocket.send_json(
                        {"type": "degraded", "reason": "event-store-unavailable"}
                    )
                    await asyncio.sleep(POLL_SECONDS)
                    continue
                if not await active(token, address, password):
                    await websocket.close(code=4401)
                    return
                if rows:
                    for event in rows:
                        cursor = event["id"]
                        await websocket.send_json(event)
                    continue

                change = await stream.probe_mailbox(password)
                if change:
                    if not await active(token, address, password):
                        await websocket.close(code=4401)
                        return
                    cursor = change["id"]
                    await websocket.send_json(change)
                else:
                    await websocket.send_json({"type": "heartbeat"})
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            await stream.close()

    return SimpleNamespace(
        router=router,
        EVENT_ID_RE=EVENT_ID_RE,
        _credentials=_credentials,
        _event_cursor=_event_cursor,
        _sse=_sse,
        _allowed_websocket_origin=_allowed_websocket_origin,
        sse_stream=sse_stream,
        websocket_stream=websocket_stream,
    )
