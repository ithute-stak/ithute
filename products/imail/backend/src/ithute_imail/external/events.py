"""External events. Bind a fresh instance to the supplied infrastructure."""

import asyncio
import json
from types import SimpleNamespace
from urllib.parse import urlsplit

from fastapi import APIRouter, WebSocket, WebSocketDisconnect


def bind(
    *,
    EXTERNAL_COOKIE,
    ExternalWebmailError,
    POLL_SECONDS,
    folder_counts,
    session_config,
    settings,
    protected=False,
):
    router = APIRouter(
        prefix="/webmail/external/events", tags=["external-webmail-events"]
    )

    def _allowed_origin(websocket: WebSocket) -> bool:
        origin = websocket.headers.get("origin")
        if not origin:
            return True
        expected = urlsplit(settings.frontend_url)
        actual = urlsplit(origin)
        return (
            actual.scheme.lower() == expected.scheme.lower()
            and actual.netloc.lower() == expected.netloc.lower()
        )

    async def active(websocket, token, config):
        try:
            if await asyncio.to_thread(session_config, token) == config:
                return True
        except ExternalWebmailError:
            pass
        await websocket.close(4401)
        return False

    @router.websocket("/ws")
    async def websocket_stream(websocket: WebSocket):
        if not _allowed_origin(websocket):
            await websocket.close(code=4403)
            return

        token = websocket.cookies.get(EXTERNAL_COOKIE)
        try:
            config = await asyncio.to_thread(session_config, token or "")
        except ExternalWebmailError:
            await websocket.close(code=4401)
            return

        await websocket.accept()
        previous: str | None = None
        try:
            await websocket.send_json({"type": "ready", "provider": "external"})
            while True:
                try:
                    if protected and not await active(websocket, token, config):
                        return
                    counts = await asyncio.to_thread(folder_counts, config)
                    if protected and not await active(websocket, token, config):
                        return
                    snapshot = json.dumps(
                        counts,
                        sort_keys=True,
                        separators=(",", ":"),
                        ensure_ascii=False,
                    )
                    if previous is None:
                        previous = snapshot
                        await websocket.send_json({"type": "heartbeat"})
                    elif snapshot != previous:
                        previous = snapshot
                        await websocket.send_json(
                            {
                                "type": "mailbox.changed",
                                "data": {"folders": counts},
                            }
                        )
                    else:
                        await websocket.send_json({"type": "heartbeat"})
                except ExternalWebmailError:
                    await websocket.send_json(
                        {"type": "degraded", "reason": "external-mailbox-unavailable"}
                    )
                await asyncio.sleep(POLL_SECONDS)
        except (WebSocketDisconnect, RuntimeError):
            pass

    return SimpleNamespace(
        router=router,
        _allowed_origin=_allowed_origin,
        websocket_stream=websocket_stream,
    )
