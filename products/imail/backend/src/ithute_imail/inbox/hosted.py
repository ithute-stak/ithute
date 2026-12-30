"""Hosted mailbox queries and mutations on authenticated IMAP sessions."""

import imaplib
import logging
from email import policy
from email.parser import BytesParser
from dataclasses import dataclass
from collections.abc import Callable

from ..compose.markup import WebmailError
from ..search import literal_search_args
from .reader import _thread_metadata, _message_timestamp, _decode

logger = logging.getLogger(__name__)


def _select(client: imaplib.IMAP4, folder: str, readonly: bool = False) -> None:
    status, _ = client.select(folder, readonly=readonly)
    if status != "OK":
        raise WebmailError("Unable to open mailbox folder")


def _fetch_raw(
    client: imaplib.IMAP4, uid: str, mark_seen: bool = False
) -> tuple[bytes, bytes | str]:
    query = "(RFC822 FLAGS)" if mark_seen else "(BODY.PEEK[] FLAGS)"
    status, fetched = client.uid("fetch", uid, query)
    if status != "OK" or not fetched:
        raise WebmailError("Message was not found")
    pair = next(
        (part for part in fetched if isinstance(part, tuple) and len(part) == 2), None
    )
    if not pair:
        raise WebmailError("Message was not found")
    return pair[1], pair[0]


def _ensure_folder(client: imaplib.IMAP4, folder: str) -> None:
    status, _ = client.status(folder, "(MESSAGES)")
    if status == "OK":
        return
    status, _ = client.create(folder)
    if status != "OK":
        raise WebmailError(f"Unable to create mailbox folder {folder}")


def _conversation_headers(client, folder: str, ids: list[str]) -> list[dict]:
    import re

    if not ids:
        return []
    fields = "(UID BODY.PEEK[HEADER.FIELDS (MESSAGE-ID IN-REPLY-TO REFERENCES FROM DATE SUBJECT)])"
    status, data = client.uid("fetch", ",".join(ids), fields)
    if status != "OK":
        raise WebmailError("Unable to load conversation headers")
    items = []
    for pair in data or []:
        if not isinstance(pair, tuple) or len(pair) != 2:
            continue
        match = re.search(rb"\bUID (\d+)\b", pair[0])
        if not match or match[1].decode() not in ids:
            continue
        parsed = BytesParser(policy=policy.default).parsebytes(
            pair[1], headersonly=True
        )
        items.append(
            {
                "uid": match[1].decode(),
                "folder": folder,
                "thread": _thread_metadata(parsed),
                "from": _decode(parsed.get("From")),
                "date": _decode(parsed.get("Date")),
                "date_unix": _message_timestamp(parsed.get("Date")),
                "subject": _decode(parsed.get("Subject")),
            }
        )
    return items


@dataclass(frozen=True)
class HostedMailbox:
    imap: Callable
    close_imap: Callable
    select: Callable
    fetch_raw: Callable
    ensure_folder: Callable
    message_json: Callable
    peek_page: Callable
    live_inbox_page: Callable
    publish_mailbox_change: Callable
    mailbox_totals: Callable
    batch_page_reads: bool = False

    def folders(self, address: str, password: str) -> list[dict]:
        client = self.imap(address, password)
        try:
            status, data = client.list()
            if status != "OK":
                raise WebmailError("Unable to list mailbox folders")
            rows = []
            for item in data or []:
                text = (
                    item.decode(errors="replace")
                    if isinstance(item, bytes)
                    else str(item)
                )
                name = text.rsplit(" ", 1)[-1].strip('"')
                rows.append({"name": name, "raw": text})
            preferred = {
                "INBOX": 0,
                "Drafts": 1,
                "Sent": 2,
                "Junk": 3,
                "Spam": 3,
                "Trash": 4,
                "Archive": 5,
            }
            rows.sort(key=lambda x: (preferred.get(x["name"], 10), x["name"].lower()))
            return rows
        finally:
            self.close_imap(client)

    def conversation_messages(
        self, address: str, password: str, folder: str, uid: str
    ) -> dict:
        """Bound mailbox work and leave unread flags intact, including for the seed."""
        import re

        if folder not in {"INBOX", "Sent"} or not re.fullmatch(r"[1-9][0-9]{0,9}", uid):
            raise ValueError("Invalid conversation selection")
        client = self.imap(address, password)
        try:
            self.select(client, folder, readonly=True)
            seed = _conversation_headers(client, folder, [uid])
            if not seed:
                raise WebmailError("Message was not found")
            thread = seed[0]["thread"]
            candidates = (
                thread["message_id_tokens"][:1]
                + thread["reference_tokens"][:1]
                + thread["in_reply_to_tokens"][:1]
                + thread["reference_tokens"][-1:]
            )

            def valid_key(key):
                return re.fullmatch(r"<[!-~]{1,498}>", key) and not any(
                    c in key for c in '"\\'
                )

            keys = [key for key in dict.fromkeys(candidates) if valid_key(key)]
            if not keys:
                return {"items": [], "partial": bool(candidates)}
            # IMAP SEARCH HEADER uses substring matching. Recheck entire tokens below.
            items = []
            partial = False
            seen = {(folder, uid)}
            searched = set()
            for depth in range(3):
                parents = []
                searched.update(keys)
                criteria = [
                    f'HEADER {field} "{key}"'
                    for key in keys
                    for field in ("Message-ID", "In-Reply-To", "References")
                ]
                search = "OR " * (len(criteria) - 1) + " ".join(criteria)
                for target in (folder, "Sent" if folder == "INBOX" else "INBOX"):
                    if depth or target != folder:
                        try:
                            self.select(client, target, readonly=True)
                        except WebmailError:
                            partial = True
                            continue
                    status, data = client.uid("search", None, "UNDELETED", search)
                    if status != "OK":
                        raise WebmailError("Unable to search conversation")
                    ids = (
                        [v.decode() for v in (data[0] or b"").split() if v.isdigit()]
                        if data
                        else []
                    )
                    if len(ids) > 50:
                        partial = True
                        ids = ids[:25] + ids[-25:]
                    ids = [v for v in ids if (target, v) not in seen]
                    seen.update((target, v) for v in ids)
                    matches = _conversation_headers(client, target, ids)
                    partial |= len(matches) != len(ids)
                    for row in matches:
                        if target == folder and row["uid"] == uid:
                            continue
                        if any(
                            set(keys).intersection(row["thread"][name])
                            for name in (
                                "message_id_tokens",
                                "in_reply_to_tokens",
                                "reference_tokens",
                            )
                        ):
                            items.append(row)
                            parents.extend(row["thread"]["reference_tokens"][:1])
                            parents.extend(row["thread"]["in_reply_to_tokens"][:1])
                pending = [
                    key
                    for key in dict.fromkeys(parents)
                    if key not in searched and valid_key(key)
                ]
                if not pending:
                    break
                partial |= len(pending) > 4 or depth == 2
                keys = pending[:4]
            return {"items": items, "partial": partial}
        finally:
            self.close_imap(client)

    def messages(
        self,
        address: str,
        password: str,
        folder: str = "INBOX",
        limit: int = 50,
        offset: int = 0,
        query: str = "",
        *,
        live: bool = False,
    ) -> dict:
        client = self.imap(address, password)
        try:
            return self._read_page(client, folder, limit, offset, query, live)
        finally:
            self.close_imap(client)

    def _summary_row(self, uid, raw, meta, previous):
        # IMAP message bytes are immutable for a UID, but flags can change
        # independently. Compare the literal too, including after UIDVALIDITY resets.
        cached = previous.get(uid) if previous else None
        if cached is None or cached[0] != raw:
            return self.message_json(uid, raw, meta)
        row = cached[1].copy()
        flags = meta.decode(errors="replace") if isinstance(meta, bytes) else str(meta)
        for name in ("Seen", "Flagged", "Answered", "Draft"):
            row[name.lower()] = "\\" + name in flags
        return row

    def _read_page(
        self,
        client,
        folder,
        limit,
        offset,
        query,
        live,
        *,
        continuous=False,
        previous=None,
        folder_counts=None,
    ):
        extra = {}
        if live:
            extra["counts"] = (
                self.mailbox_totals(client)
                if folder_counts is None
                else [dict(row) for row in folder_counts]
            )
        self.select(client, folder, readonly=True)
        status, data = client.uid("search", None, *literal_search_args(query))
        if status != "OK":
            raise WebmailError("Unable to search mailbox")
        uids = data[0].decode(errors="replace").split() if data and data[0] else []
        uids.reverse()
        unseen = None
        if live and folder.upper() == "INBOX" and not query.strip():
            uids, batch, unseen = self.live_inbox_page(
                client, uids, extra["counts"], offset, limit, continuous=continuous
            )
            selected = uids[offset : offset + limit]
        else:
            selected = uids[offset : offset + limit]
            # Keep the host adapter's original single-message contract.
            # Standalone pages use bounded literals with individual fallback.
            batch = (
                self.peek_page(client, selected)
                if (live and limit > 1 and selected)
                or (self.batch_page_reads and 1 < len(selected) <= 100)
                else {}
            )
        rows = []
        skipped = 0
        retained = {}
        for uid in selected:
            try:
                raw, meta = batch.get(uid) or self.fetch_raw(
                    client, uid, mark_seen=False
                )
                row = self._summary_row(uid, raw, meta, previous)
                if previous is not None and len(raw) <= 16384:
                    retained[uid] = (raw, row)
                if unseen is not None:
                    row["seen"] = uid not in unseen
                rows.append(row)
            except Exception as exc:
                skipped += 1
                logger.warning(
                    "Skipping unreadable webmail message folder=%s uid=%s: %s",
                    folder,
                    uid,
                    exc,
                )
        if previous is not None:
            previous.clear()
            previous.update(retained)
        return {
            **extra,
            "items": rows,
            "total": len(uids),
            "folder": folder,
            "limit": limit,
            "offset": offset,
            "query": query.strip(),
            "skipped": skipped,
        }

    def messages_with_bodies(
        self,
        address: str,
        password: str,
        folder: str = "INBOX",
        limit: int = 20,
        offset: int = 0,
        query: str = "",
    ) -> dict:
        """Fetch a bounded page of full messages over one IMAP session.

        This is intended for intelligence/scanning workloads. It uses BODY.PEEK so
        analysis never marks a message as read merely because a model inspected it.
        """
        client = self.imap(address, password)
        try:
            self.select(client, folder, readonly=True)
            status, data = client.uid("search", None, *literal_search_args(query))
            if status != "OK":
                raise WebmailError("Unable to search mailbox")

            uids = data[0].decode(errors="replace").split() if data and data[0] else []
            uids.reverse()
            selected = uids[offset : offset + limit]
            rows = []
            skipped = 0
            for uid in selected:
                try:
                    raw, meta = self.fetch_raw(client, uid, mark_seen=False)
                    rows.append(self.message_json(uid, raw, meta, include_body=True))
                except Exception as exc:
                    skipped += 1
                    logger.warning(
                        "Skipping unreadable intelligence message folder=%s uid=%s: %s",
                        folder,
                        uid,
                        exc,
                    )
            return {
                "items": rows,
                "total": len(uids),
                "folder": folder,
                "limit": limit,
                "offset": offset,
                "query": query.strip(),
                "skipped": skipped,
            }
        finally:
            self.close_imap(client)

    def message(
        self,
        address: str,
        password: str,
        uid: str,
        folder: str = "INBOX",
        *,
        rich_mobile=False,
    ) -> dict:
        client = self.imap(address, password)
        try:
            self.select(client, folder, readonly=False)
            raw, meta = self.fetch_raw(client, uid, mark_seen=True)
            try:
                return self.message_json(
                    uid, raw, meta, include_body=True, rich_mobile=rich_mobile
                )
            except Exception as exc:
                logger.warning(
                    "Unable to parse webmail message folder=%s uid=%s: %s",
                    folder,
                    uid,
                    exc,
                )
                raise WebmailError("Unable to read message") from exc
        finally:
            self.close_imap(client)

    def set_flags(
        self,
        address: str,
        password: str,
        uid: str,
        folder: str,
        seen: bool | None = None,
        flagged: bool | None = None,
        answered: bool | None = None,
    ) -> dict:
        client = self.imap(address, password)
        try:
            self.select(client, folder, readonly=False)
            changes = (
                ("\\Seen", seen),
                ("\\Flagged", flagged),
                ("\\Answered", answered),
            )
            for flag, value in changes:
                if value is None:
                    continue
                operation = "+FLAGS.SILENT" if value else "-FLAGS.SILENT"
                status, _ = client.uid("store", uid, operation, f"({flag})")
                if status != "OK":
                    raise WebmailError("Unable to update message flags")
            raw, meta = self.fetch_raw(client, uid, mark_seen=False)
            self.publish_mailbox_change(address, "flags_changed")
            try:
                return self.message_json(uid, raw, meta)
            except Exception as exc:
                logger.warning(
                    "Unable to parse webmail message after flag update folder=%s uid=%s: %s",
                    folder,
                    uid,
                    exc,
                )
                raise WebmailError("Unable to read message") from exc
        finally:
            self.close_imap(client)

    def move_message(
        self, address: str, password: str, uid: str, folder: str, destination: str
    ) -> dict:
        if folder == destination:
            raise WebmailError("Source and destination folders are the same")
        client = self.imap(address, password)
        try:
            self.select(client, folder, readonly=False)
            self.ensure_folder(client, destination)
            status, _ = client.uid("copy", uid, destination)
            if status != "OK":
                raise WebmailError("Unable to copy message to destination folder")
            status, _ = client.uid("store", uid, "+FLAGS.SILENT", "(\\Deleted)")
            if status != "OK":
                raise WebmailError("Unable to remove source message")
            client.expunge()
            self.publish_mailbox_change(address, "message_moved")
            return {"moved": True, "uid": uid, "from": folder, "to": destination}
        finally:
            self.close_imap(client)

    def delete_message(
        self, address: str, password: str, uid: str, folder: str
    ) -> dict:
        if folder.lower() not in {"trash", "deleted", "deleted items"}:
            return self.move_message(address, password, uid, folder, "Trash")
        client = self.imap(address, password)
        try:
            self.select(client, folder, readonly=False)
            status, _ = client.uid("store", uid, "+FLAGS.SILENT", "(\\Deleted)")
            if status != "OK":
                raise WebmailError("Unable to delete message")
            client.expunge()
            self.publish_mailbox_change(address, "message_deleted")
            return {"deleted": True, "uid": uid, "folder": folder}
        finally:
            self.close_imap(client)

    def attachment(
        self, address: str, password: str, uid: str, folder: str, index: int
    ) -> tuple[str, str, bytes]:
        client = self.imap(address, password)
        try:
            self.select(client, folder, readonly=True)
            raw, _ = self.fetch_raw(client, uid, mark_seen=False)
            parsed = BytesParser(policy=policy.default).parsebytes(raw)
            candidates = []
            for part in parsed.walk():
                if (
                    part.get_filename()
                    or part.get_content_disposition() == "attachment"
                ):
                    candidates.append(part)
            if index < 0 or index >= len(candidates):
                raise WebmailError("Attachment was not found")
            part = candidates[index]
            filename = part.get_filename() or f"attachment-{index + 1}"
            return (
                filename,
                part.get_content_type(),
                part.get_payload(decode=True) or b"",
            )
        finally:
            self.close_imap(client)
