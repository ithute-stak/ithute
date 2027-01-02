"""Shared, low-latency hints for active hosted inboxes only."""

import asyncio
import hmac
import secrets
import time
import json
import logging
from contextlib import contextmanager

from dataclasses import dataclass
from collections.abc import Callable
from dataclasses import field

log = logging.getLogger(__name__)


def _status(client):
    # UIDNEXT also catches delivery accompanied by an expunge.
    status, rows = client.status("INBOX", "(UIDVALIDITY UIDNEXT MESSAGES UNSEEN)")
    if status != "OK" or not rows or not rows[0]:
        raise RuntimeError("Inbox status unavailable")
    return rows[0]


def _sent_status(client):
    status, rows = client.status("Sent", "(UIDVALIDITY UIDNEXT MESSAGES UNSEEN)")
    return rows[0] if status == "OK" and rows else None


def _offer(queue, page):
    if queue.full():
        queue.get_nowait()
    queue.put_nowait(page)


@dataclass
class InboxWatch:
    imap: Callable
    close_imap: Callable
    publish_mail_event: Callable
    snapshot: Callable
    watches: dict = field(default_factory=dict, init=False)
    watch_key: bytes = field(
        default_factory=lambda: secrets.token_bytes(32), init=False, repr=False
    )

    async def _watch(self, address, password, stop, subscribers, sent=False):
        # Finish any outstanding IMAP command before closing its connection.
        loop = asyncio.get_running_loop()
        while not stop.is_set():
            client = None
            try:
                client = await asyncio.to_thread(self.imap, address, password)
                expires = loop.time() + 300
                previous = previous_sent = None
                summaries = {}
                folders = {}
                last_change = 0.0
                while not stop.is_set() and loop.time() < expires:
                    current = await asyncio.to_thread(_status, client)
                    sent_status = (
                        await asyncio.to_thread(_sent_status, client) if sent else None
                    )
                    if loop.time() - last_change > 3:
                        summaries.clear()
                    # Refresh other folders once after a burst, even if delivery stops.
                    flush = (
                        subscribers
                        and folders.get("pending")
                        and time.monotonic() >= folders["expires"]
                    )
                    if (
                        current != previous or sent_status != previous_sent or flush
                    ) and not stop.is_set():
                        if subscribers:
                            page = None
                            if not sent or sent_status:
                                page = await asyncio.to_thread(
                                    self.snapshot,
                                    client,
                                    address,
                                    summaries,
                                    folders,
                                    "Sent" if sent else "INBOX",
                                )
                            previous_sent = sent_status
                            last_change = loop.time()
                            for queue in subscribers:
                                _offer(queue, page)
                        elif previous is not None:
                            # Briefly group changes for clients using hints only.
                            for _ in range(2):
                                await asyncio.sleep(0.08)
                                if stop.is_set():
                                    return
                                latest = await asyncio.to_thread(_status, client)
                                if current == latest:
                                    break
                                current = latest
                        # First hint closes the gap between initial render and subscription.
                        if current != previous:
                            event = await asyncio.to_thread(
                                self.publish_mail_event, address, "inbox.changed"
                            )
                            if event or subscribers:
                                previous = current
                    try:
                        # Poll quickly only while actively draining a burst.
                        interval = (
                            0.05
                            if subscribers and loop.time() - last_change < 1
                            else 0.2
                        )
                        await asyncio.wait_for(stop.wait(), interval)
                    except asyncio.TimeoutError:
                        pass
            except Exception:
                for queue in subscribers:
                    _offer(queue, None)
                log.debug("Inbox monitor reconnecting", exc_info=True)
                try:
                    await asyncio.wait_for(stop.wait(), 2)
                except asyncio.TimeoutError:
                    pass
            finally:
                if client is not None:
                    await asyncio.to_thread(self.close_imap, client)

    @contextmanager
    def watch_inbox(self, address, password, *, pages=False, sent=False):
        """Share one connection per mailbox and view in this worker, only while SSE is open."""
        normalized = address.strip().lower()
        # Never share a private page with a session holding different credentials.
        pages = pages or sent
        key = (
            (normalized, hmac.digest(self.watch_key, password.encode(), "sha256"), sent)
            if pages
            else normalized
        )
        if key not in self.watches:
            stop = asyncio.Event()
            subscribers = set()
            task = asyncio.create_task(
                self._watch(normalized, password, stop, subscribers, sent)
            )
            self.watches[key] = (task, stop, set(), subscribers)
        task, stop, listeners, subscribers = self.watches[key]
        listener = object()
        listeners.add(listener)
        queue = asyncio.Queue(maxsize=1) if pages else None
        if queue is not None:
            subscribers.add(queue)
        try:
            yield queue
        finally:
            subscribers.discard(queue)
            listeners.remove(listener)
            if not listeners:
                stop.set()
                del self.watches[key]


def snapshot(read_page, client, address, summaries, folders, folder="INBOX"):
    # Never put message contents into Redis. The authenticated SSE subscriber
    # gets a single page on the already connected, read-only IMAP session.
    try:
        # The watch owns this short-lived cache. Inbox totals always come
        # from the same fresh UID and UNSEEN searches as the visible rows.
        now = time.monotonic()
        reuse = folder == "INBOX" and now < folders.get("expires", 0)
        page = read_page(
            client,
            folder,
            50,
            0,
            "",
            True,
            continuous=True,
            previous=summaries,
            folder_counts=folders["counts"] if reuse else None,
        )
        if not reuse:
            folders.update(counts=page["counts"], expires=now + 0.75)
        folders["pending"] = reuse
    finally:
        if client.state == "SELECTED":
            client.unselect()
    if page["skipped"]:
        return None
    data = json.dumps({**page, "address": address}, separators=(",", ":"))
    return data if len(data) <= 512 * 1024 else None
