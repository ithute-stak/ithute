"""Bounded UID snapshots. Reuse only unchanged literals on the selected connection."""

import imaplib
import re
from dataclasses import dataclass
from collections.abc import Callable

from ..compose.markup import WebmailError


def mailbox_totals(client) -> list[dict]:
    status, data = client.list()
    if status != "OK":
        raise WebmailError("Unable to list mailbox folders")
    rows = []
    for item in data or []:
        text = item.decode(errors="replace") if isinstance(item, bytes) else str(item)
        name = text.rsplit(" ", 1)[-1].strip('"')
        s, result = client.status(name, "(MESSAGES UNSEEN)")
        values = (
            result[0].decode(errors="replace")
            if s == "OK" and result and result[0]
            else ""
        )
        m = re.search(r"MESSAGES\s+(\d+).*UNSEEN\s+(\d+)", values)
        rows.append(
            {
                "name": name,
                "messages": int(m.group(1)) if m else 0,
                "unseen": int(m.group(2)) if m else 0,
            }
        )
    return rows


def _peek_page(client, selected):
    """Read up to 64 KiB per UID. Omit ambiguous or truncated results for fallback."""

    try:
        status, parts = client.uid(
            "fetch", ",".join(selected), "(UID FLAGS BODY.PEEK[]<0.65536>)"
        )
    except imaplib.IMAP4.error:
        return {}
    result = {}
    seen = set()
    if status == "OK":
        for part in parts or []:
            if not isinstance(part, tuple) or len(part) != 2:
                continue
            meta, raw = part
            if not isinstance(meta, bytes):
                continue
            matches = re.findall(rb"\bUID (\d+)\b", meta)
            if len(matches) != 1:
                continue
            uid = matches[0].decode("ascii")
            if uid not in selected:
                continue
            if uid in seen:
                # An ambiguous batch must use the original individual read.
                result.pop(uid, None)
                continue
            seen.add(uid)
            if b"FLAGS (" in meta and isinstance(raw, bytes) and len(raw) < 65536:
                result[uid] = raw, meta
    return result


@dataclass(frozen=True)
class PageSync:
    peek_page: Callable = _peek_page

    def _live_inbox_page(
        self, client, uids, counts, offset, limit, *, continuous=False
    ):
        """Catch up on the selected connection before decoding any message bodies."""
        import time

        def search(key):
            status, data = client.uid("search", None, key)
            if status != "OK" or not data or data[0] is None:
                raise WebmailError("Unable to verify inbox snapshot")
            return data[0].decode("ascii").split()

        inbox = next((row for row in counts if row["name"].upper() == "INBOX"), None)
        if inbox is None:
            raise WebmailError("Inbox totals unavailable")
        batch = {}
        moving = inbox["messages"] != len(uids)
        # During a burst, poll membership instead of downloading a moving page
        # on every attempt. Share one short settling budget across all retries.
        deadline = time.monotonic() + (0 if continuous else 1.35)
        for attempt in range(4):
            if moving:
                for _ in range(12):
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    time.sleep(min(0.12, remaining))
                    latest = search("ALL")[::-1]
                    if latest == uids:
                        break
                    uids = latest
            selected = uids[offset : offset + limit]
            batch = {uid: batch[uid] for uid in selected if uid in batch}
            missing = [uid for uid in selected if uid not in batch]
            if missing:
                batch.update(self.peek_page(client, missing))
            # The two ALL searches bracket the unread snapshot. Reuse immutable
            # literals on a shifted page, but take seen flags from the final search.
            unseen = set(search("UNSEEN"))
            current = search("ALL")[::-1]
            stable = current == uids
            # Descending UIDs on one selected connection: a strict suffix proves
            # every original message is still present. Freeze at the earlier UID
            # boundary if arrivals continue. The next hint covers the new prefix.
            exhausted = attempt == 3 or time.monotonic() >= deadline
            appended = (
                exhausted
                and len(current) > len(uids)
                and current[len(current) - len(uids) :] == uids
            )
            if (stable or appended) and unseen.issubset(current):
                if appended:
                    unseen.intersection_update(uids)
                inbox.update(messages=len(uids), unseen=len(unseen))
                return uids, batch, unseen
            uids = current
            moving = True
        raise WebmailError("Inbox changed during refresh")


@dataclass(frozen=True)
class FolderCounts:
    imap: Callable
    scan_contact_folder: Callable
    totals: Callable = mailbox_totals

    def folder_counts(
        self, address: str, password: str, *, discover_contacts: bool = True
    ) -> list[dict]:
        client = self.imap(address, password)
        try:
            rows = self.totals(client)
            if not discover_contacts:
                return rows

            # Contact discovery is intentionally best-effort. It scans recent Inbox
            # and Sent headers using the already-authenticated IMAP session, so
            # normal mailbox refreshes continuously grow compose autocomplete.
            try:
                inbox_name = next(
                    (row["name"] for row in rows if row["name"].lower() == "inbox"),
                    "INBOX",
                )
                sent_name = next(
                    (row["name"] for row in rows if "sent" in row["name"].lower()), ""
                )
                self.scan_contact_folder(client, address, inbox_name, "incoming")
                if sent_name:
                    self.scan_contact_folder(client, address, sent_name, "outgoing")
            except Exception:
                pass
            return rows
        finally:
            try:
                client.logout()
            except Exception:
                pass
