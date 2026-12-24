"""Shared, low-latency hints for active hosted inboxes only."""
import asyncio
import logging
from contextlib import contextmanager

from app.services.mail_events import publish_mail_event
from app.services.webmail import _close_imap, _imap

log = logging.getLogger(__name__)
_watches = {}


def _status(client):
    # UIDNEXT also catches delivery accompanied by an expunge.
    status, rows = client.status("INBOX", "(UIDVALIDITY UIDNEXT MESSAGES UNSEEN)")
    if status != "OK" or not rows or not rows[0]:
        raise RuntimeError("Inbox status unavailable")
    return rows[0]


async def _watch(address, password, stop):
    # Finish any outstanding IMAP command before closing its connection.
    loop = asyncio.get_running_loop()
    while not stop.is_set():
        client = None
        try:
            client = await asyncio.to_thread(_imap, address, password)
            expires = loop.time() + 300
            previous = None
            while not stop.is_set() and loop.time() < expires:
                current = await asyncio.to_thread(_status, client)
                if current != previous and not stop.is_set():
                    # Coalesce rapid deliveries, but never starve a continuous stream.
                    if previous is not None:
                        for _ in range(8):
                            await asyncio.sleep(0.1)
                            if stop.is_set():
                                return
                            latest = await asyncio.to_thread(_status, client)
                            if current == latest:
                                break
                            current = latest
                    # First hint closes the gap between initial render and subscription.
                    event = await asyncio.to_thread(publish_mail_event, address, "inbox.changed")
                    if event:
                        previous = current
                try:
                    await asyncio.wait_for(stop.wait(), 0.25)
                except asyncio.TimeoutError:
                    pass
        except Exception:
            log.debug("Inbox monitor reconnecting", exc_info=True)
            try:
                await asyncio.wait_for(stop.wait(), 2)
            except asyncio.TimeoutError:
                pass
        finally:
            if client is not None:
                await asyncio.to_thread(_close_imap, client)


@contextmanager
def watch_inbox(address, password):
    """Share one connection per mailbox in this worker, only while SSE is open."""
    key = address.strip().lower()
    if key not in _watches:
        stop = asyncio.Event()
        task = asyncio.create_task(_watch(key, password, stop))
        _watches[key] = (task, stop, set())
    task, stop, listeners = _watches[key]
    listener = object()
    listeners.add(listener)
    try:
        yield
    finally:
        listeners.remove(listener)
        if not listeners:
            stop.set()
            del _watches[key]
