"""Lifecycle and mailbox event policy shared by composing applications."""

import asyncio
from collections.abc import Callable
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from dataclasses import dataclass

from fastapi import HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

from .errors import WebmailError

WEBMAIL_REALTIME_MUTATION_PREFIXES = (
    "/api/v1/webmail/messages/",
    "/api/v1/webmail/drafts",
    "/api/v1/webmail/send",
    "/api/v1/webmail/send-rich",
)


def lifespan_for(
    *, services=None, checkout_worker=None, checkout_enabled=None, start_scheduler=None
):
    """Start each configured worker once per app lifespan, unwind in reverse order."""

    @asynccontextmanager
    async def lifespan(app):
        async with AsyncExitStack() as stack:
            if services is not None:
                await stack.enter_async_context(services(app))
            if start_scheduler is not None:
                stop = start_scheduler()
                if stop is not None:
                    stack.push_async_callback(asyncio.to_thread, stop)
            task = None
            if (
                checkout_worker is not None
                and checkout_enabled is not None
                and checkout_enabled()
            ):
                task = asyncio.create_task(checkout_worker())
            try:
                yield
            finally:
                if task is not None:
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task

    return lifespan


@dataclass(frozen=True)
class MailEvents:
    cookie: str
    credentials: Callable
    publish: Callable

    async def after_response(self, request: Request, response: Response) -> None:
        if (
            request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}
            and 200 <= response.status_code < 400
            and request.url.path.startswith(WEBMAIL_REALTIME_MUTATION_PREFIXES)
        ):
            await run_in_threadpool(self._notify, request)

    def _notify(self, request):
        token = request.cookies.get(self.cookie)
        if not token and "x-imail-account-id" not in request.headers:
            return
        try:
            address, _ = self.credentials(request, token)
        except (HTTPException, WebmailError):
            return
        self.publish(
            address,
            "mailbox.changed",
            {
                "source": "webmail",
                "method": request.method.upper(),
                "path": request.url.path.removeprefix("/api/v1/webmail"),
            },
        )
