"""External and connected mailbox reads, flags, moves and attachment downloads."""

import imaplib
import re
from html import unescape
from re import sub
from email import policy
from email.parser import BytesParser
from dataclasses import dataclass
from collections.abc import Callable

from ..search import literal_search_args, filter_attachment_rows, parse_mail_search


class ExternalWebmailError(RuntimeError):
    pass


class ConnectedMailError(RuntimeError):
    pass


def _folder_name(item: bytes | str) -> str:
    text = item.decode(errors="replace") if isinstance(item, bytes) else str(item)
    match = re.search(r'\)\s+(?:"[^"]*"|NIL)\s+(?:"((?:[^"\\]|\\.)*)"|(.*))$', text)
    if match:
        value = (match.group(1) or match.group(2) or "").strip()
        return value.replace('\\"', '"')
    return text.rsplit(" ", 1)[-1].strip('"')


def _list_folder_names(client: imaplib.IMAP4) -> list[str]:
    status, data = client.list()
    if status != "OK":
        raise ExternalWebmailError("Unable to list external mailbox folders")
    names = [_folder_name(item) for item in data or []]
    names = [name for name in names if name]
    preferred = {
        "inbox": 0,
        "drafts": 1,
        "sent": 2,
        "sent items": 2,
        "spam": 3,
        "junk": 3,
        "trash": 4,
        "deleted items": 4,
        "archive": 5,
        "all mail": 5,
    }
    return sorted(
        dict.fromkeys(names),
        key=lambda name: (preferred.get(name.lower(), 10), name.lower()),
    )


def _folder_for(names: list[str], role: str) -> str | None:
    candidates = {
        "sent": ["sent", "sent items", "sent messages", "inbox.sent"],
        "drafts": ["drafts", "draft", "inbox.drafts"],
        "trash": ["trash", "deleted items", "deleted messages", "bin", "inbox.trash"],
        "archive": ["archive", "archives", "all mail", "inbox.archive"],
    }[role]
    lowered = {name.lower(): name for name in names}
    for candidate in candidates:
        if candidate in lowered:
            return lowered[candidate]
    for name in names:
        lower = name.lower()
        if any(candidate in lower for candidate in candidates):
            return name
    return None


def _select(client: imaplib.IMAP4, folder: str, readonly: bool = False) -> None:
    status, _ = client.select(folder, readonly=readonly)
    if status != "OK":
        raise ExternalWebmailError("Unable to open external mailbox folder")


def _fetch_raw(
    client: imaplib.IMAP4, uid: str, mark_seen: bool = False
) -> tuple[bytes, bytes | str]:
    query = "(RFC822 FLAGS)" if mark_seen else "(BODY.PEEK[] FLAGS)"
    status, fetched = client.uid("fetch", uid, query)
    if status != "OK" or not fetched:
        raise ExternalWebmailError("Message was not found")
    pair = next(
        (part for part in fetched if isinstance(part, tuple) and len(part) == 2), None
    )
    if not pair:
        raise ExternalWebmailError("Message was not found")
    return pair[1], pair[0]


def _plain_body(message) -> str:
    if message.is_multipart():
        for part in message.walk():
            if (
                part.get_content_type() == "text/plain"
                and part.get_content_disposition() != "attachment"
            ):
                try:
                    return part.get_content()
                except Exception:
                    payload = part.get_payload(decode=True) or b""
                    return payload.decode(
                        part.get_content_charset() or "utf-8", errors="replace"
                    )
        for part in message.walk():
            if (
                part.get_content_type() == "text/html"
                and part.get_content_disposition() != "attachment"
            ):
                try:
                    html = part.get_content()
                except Exception:
                    html = (part.get_payload(decode=True) or b"").decode(
                        part.get_content_charset() or "utf-8", errors="replace"
                    )
                return unescape(sub(r"<[^>]+>", " ", html))
        return ""
    try:
        value = message.get_content()
    except Exception:
        value = (message.get_payload(decode=True) or b"").decode(
            message.get_content_charset() or "utf-8", errors="replace"
        )
    if message.get_content_type() == "text/html":
        value = unescape(sub(r"<[^>]+>", " ", value))
    return value


def _attachments(message) -> list[dict]:
    rows = []
    index = 0
    for part in message.walk():
        filename = part.get_filename()
        if filename or part.get_content_disposition() == "attachment":
            payload = part.get_payload(decode=True) or b""
            rows.append(
                {
                    "index": index,
                    "filename": filename or f"attachment-{index + 1}",
                    "content_type": part.get_content_type(),
                    "size": len(payload),
                }
            )
            index += 1
    return rows


def _message_json(
    uid: str, raw: bytes, meta: bytes | str = b"", include_body: bool = False
) -> dict:
    parsed = BytesParser(policy=policy.default).parsebytes(raw)
    meta_text = meta.decode(errors="replace") if isinstance(meta, bytes) else str(meta)
    body = _plain_body(parsed)
    row = {
        "uid": uid,
        "message_id": str(parsed.get("Message-ID") or ""),
        "in_reply_to": str(parsed.get("In-Reply-To") or ""),
        "references": str(parsed.get("References") or ""),
        "from": str(parsed.get("From") or ""),
        "to": str(parsed.get("To") or ""),
        "cc": str(parsed.get("Cc") or ""),
        "reply_to": str(parsed.get("Reply-To") or ""),
        "subject": str(parsed.get("Subject") or "(no subject)"),
        "date": str(parsed.get("Date") or ""),
        "seen": "\\Seen" in meta_text,
        "flagged": "\\Flagged" in meta_text,
        "answered": "\\Answered" in meta_text,
        "draft": "\\Draft" in meta_text,
        "snippet": " ".join(body.split())[:240],
        "attachments": _attachments(parsed),
    }
    if include_body:
        row["body_text"] = body
    return row


def _ensure_folder(client: imaplib.IMAP4, folder: str) -> None:
    status, _ = client.status(folder, "(MESSAGES)")
    if status == "OK":
        return
    status, _ = client.create(folder)
    if status != "OK":
        raise ExternalWebmailError(f"Unable to create mailbox folder {folder}")


@dataclass(frozen=True)
class ProviderMailbox:
    imap: Callable
    select: Callable
    fetch_raw: Callable
    message_json: Callable
    ensure_folder: Callable
    folder_for: Callable
    list_folder_names: Callable


class ExternalMailbox(ProviderMailbox):
    def folders(self, config) -> list[dict]:
        client = self.imap(config)
        try:
            return [
                {"name": name, "raw": name} for name in self.list_folder_names(client)
            ]
        finally:
            try:
                client.logout()
            except Exception:
                pass

    def folder_counts(self, config) -> list[dict]:
        client = self.imap(config)
        try:
            rows = []
            for name in self.list_folder_names(client):
                status, result = client.status(name, "(MESSAGES UNSEEN)")
                raw = (
                    result[0].decode(errors="replace")
                    if status == "OK" and result and result[0]
                    else ""
                )
                messages_match = re.search(r"MESSAGES\s+(\d+)", raw, re.IGNORECASE)
                unseen_match = re.search(r"UNSEEN\s+(\d+)", raw, re.IGNORECASE)
                rows.append(
                    {
                        "name": name,
                        "messages": int(messages_match.group(1))
                        if messages_match
                        else 0,
                        "unseen": int(unseen_match.group(1)) if unseen_match else 0,
                    }
                )
            return rows
        finally:
            try:
                client.logout()
            except Exception:
                pass

    def messages(
        self,
        config,
        folder: str = "INBOX",
        limit: int = 50,
        offset: int = 0,
        query: str = "",
    ) -> dict:
        client = self.imap(config)
        try:
            self.select(client, folder, readonly=True)
            status, data = client.uid("search", None, *literal_search_args(query))
            if status != "OK":
                raise ExternalWebmailError("Unable to search external mailbox")
            uids = data[0].decode(errors="replace").split() if data and data[0] else []
            uids.reverse()
            selected = uids[offset : offset + limit]
            rows = []
            for uid in selected:
                try:
                    raw, meta = self.fetch_raw(client, uid, mark_seen=False)
                    rows.append(self.message_json(uid, raw, meta))
                except ExternalWebmailError:
                    continue
            return {
                "items": rows,
                "total": len(uids),
                "folder": folder,
                "limit": limit,
                "offset": offset,
                "query": query.strip(),
            }
        finally:
            try:
                client.logout()
            except Exception:
                pass

    def message(self, config, uid: str, folder: str = "INBOX") -> dict:
        client = self.imap(config)
        try:
            self.select(client, folder, readonly=False)
            raw, meta = self.fetch_raw(client, uid, mark_seen=True)
            return self.message_json(uid, raw, meta, include_body=True)
        finally:
            try:
                client.logout()
            except Exception:
                pass

    def set_flags(
        self,
        config,
        uid: str,
        folder: str,
        seen: bool | None = None,
        flagged: bool | None = None,
        answered: bool | None = None,
    ) -> dict:
        client = self.imap(config)
        try:
            self.select(client, folder, readonly=False)
            for flag, value in (
                ("\\Seen", seen),
                ("\\Flagged", flagged),
                ("\\Answered", answered),
            ):
                if value is None:
                    continue
                operation = "+FLAGS.SILENT" if value else "-FLAGS.SILENT"
                status, _ = client.uid("store", uid, operation, f"({flag})")
                if status != "OK":
                    raise ExternalWebmailError("Unable to update message flags")
            raw, meta = self.fetch_raw(client, uid, mark_seen=False)
            return self.message_json(uid, raw, meta)
        finally:
            try:
                client.logout()
            except Exception:
                pass

    def move_message(self, config, uid: str, folder: str, destination: str) -> dict:
        if folder.lower() == destination.lower():
            raise ExternalWebmailError("Source and destination folders are the same")
        client = self.imap(config)
        try:
            self.select(client, folder, readonly=False)
            self.ensure_folder(client, destination)
            status, _ = client.uid("copy", uid, destination)
            if status != "OK":
                raise ExternalWebmailError("Unable to copy message")
            status, _ = client.uid("store", uid, "+FLAGS.SILENT", "(\\Deleted)")
            if status != "OK":
                raise ExternalWebmailError("Unable to remove source message")
            client.expunge()
            return {"moved": True, "uid": uid, "from": folder, "to": destination}
        finally:
            try:
                client.logout()
            except Exception:
                pass

    def delete_message(self, config, uid: str, folder: str) -> dict:
        client = self.imap(config)
        try:
            names = self.list_folder_names(client)
            trash = self.folder_for(names, "trash") or "Trash"
        finally:
            try:
                client.logout()
            except Exception:
                pass
        if folder.lower() != trash.lower():
            return self.move_message(config, uid, folder, trash)
        client = self.imap(config)
        try:
            self.select(client, folder, readonly=False)
            status, _ = client.uid("store", uid, "+FLAGS.SILENT", "(\\Deleted)")
            if status != "OK":
                raise ExternalWebmailError("Unable to delete message")
            client.expunge()
            return {"deleted": True, "uid": uid, "folder": folder}
        finally:
            try:
                client.logout()
            except Exception:
                pass

    def attachment(
        self, config, uid: str, folder: str, index: int
    ) -> tuple[str, str, bytes]:
        client = self.imap(config)
        try:
            self.select(client, folder, readonly=True)
            raw, _ = self.fetch_raw(client, uid, mark_seen=False)
            parsed = BytesParser(policy=policy.default).parsebytes(raw)
            candidates = [
                part
                for part in parsed.walk()
                if part.get_filename() or part.get_content_disposition() == "attachment"
            ]
            if index < 0 or index >= len(candidates):
                raise ExternalWebmailError("Attachment was not found")
            part = candidates[index]
            return (
                part.get_filename() or f"attachment-{index + 1}",
                part.get_content_type(),
                part.get_payload(decode=True) or b"",
            )
        finally:
            try:
                client.logout()
            except Exception:
                pass


class ConnectedMailbox(ProviderMailbox):
    def folders(self, config) -> list[dict]:
        client = self.imap(config)
        try:
            return [
                {"name": name, "raw": name} for name in self.list_folder_names(client)
            ]
        except ExternalWebmailError as exc:
            raise ConnectedMailError(str(exc)) from exc
        finally:
            try:
                client.logout()
            except Exception:
                pass

    def folder_counts(self, config) -> list[dict]:
        client = self.imap(config)
        try:
            rows = []
            for name in self.list_folder_names(client):
                status, result = client.status(name, "(MESSAGES UNSEEN)")
                raw = (
                    result[0].decode(errors="replace")
                    if status == "OK" and result and result[0]
                    else ""
                )
                import re

                messages_match = re.search(r"MESSAGES\s+(\d+)", raw, re.IGNORECASE)
                unseen_match = re.search(r"UNSEEN\s+(\d+)", raw, re.IGNORECASE)
                rows.append(
                    {
                        "name": name,
                        "messages": int(messages_match.group(1))
                        if messages_match
                        else 0,
                        "unseen": int(unseen_match.group(1)) if unseen_match else 0,
                    }
                )
            return rows
        finally:
            try:
                client.logout()
            except Exception:
                pass

    def messages(
        self,
        config,
        folder: str = "INBOX",
        limit: int = 50,
        offset: int = 0,
        query: str = "",
    ) -> dict:
        client = self.imap(config)
        try:
            self.select(client, folder, readonly=True)
            plan = parse_mail_search(query)
            status, data = client.uid("search", None, *plan.criteria)
            if status != "OK":
                raise ConnectedMailError("Unable to search connected mailbox")
            uids = data[0].decode(errors="replace").split() if data and data[0] else []
            uids.reverse()
            # Attachment queries require message MIME inspection. Fetch a wider
            # bounded window, filter it, then apply the requested page offset.
            window = (
                uids[: min(len(uids), max(offset + limit * 4, limit))]
                if plan.post_filter_required
                else uids
            )
            rows = []
            for uid in window:
                try:
                    raw, meta = self.fetch_raw(client, uid, mark_seen=False)
                    rows.append(self.message_json(uid, raw, meta))
                except ExternalWebmailError:
                    continue
            rows = filter_attachment_rows(rows, query)
            page = (
                rows[offset : offset + limit]
                if plan.post_filter_required
                else rows[offset : offset + limit]
            )
            return {
                "items": page,
                "total": len(rows) if plan.post_filter_required else len(uids),
                "folder": folder,
                "limit": limit,
                "offset": offset,
                "query": query.strip(),
            }
        finally:
            try:
                client.logout()
            except Exception:
                pass

    def message(self, config, uid: str, folder: str = "INBOX") -> dict:
        client = self.imap(config)
        try:
            self.select(client, folder, readonly=False)
            raw, meta = self.fetch_raw(client, uid, mark_seen=True)
            return self.message_json(uid, raw, meta, include_body=True)
        finally:
            try:
                client.logout()
            except Exception:
                pass

    def set_flags(
        self,
        config,
        uid: str,
        folder: str,
        *,
        seen: bool | None = None,
        flagged: bool | None = None,
        answered: bool | None = None,
    ) -> dict:
        client = self.imap(config)
        try:
            self.select(client, folder, readonly=False)
            for flag, value in (
                ("\\Seen", seen),
                ("\\Flagged", flagged),
                ("\\Answered", answered),
            ):
                if value is None:
                    continue
                operation = "+FLAGS.SILENT" if value else "-FLAGS.SILENT"
                status, _ = client.uid("store", uid, operation, f"({flag})")
                if status != "OK":
                    raise ConnectedMailError("Unable to update message flags")
            raw, meta = self.fetch_raw(client, uid, mark_seen=False)
            return self.message_json(uid, raw, meta)
        finally:
            try:
                client.logout()
            except Exception:
                pass

    def move_message(self, config, uid: str, folder: str, destination: str) -> dict:
        if folder.lower() == destination.lower():
            raise ConnectedMailError("Source and destination folders are the same")
        client = self.imap(config)
        try:
            self.select(client, folder, readonly=False)
            self.ensure_folder(client, destination)
            status, _ = client.uid("copy", uid, destination)
            if status != "OK":
                raise ConnectedMailError("Unable to copy message")
            status, _ = client.uid("store", uid, "+FLAGS.SILENT", "(\\Deleted)")
            if status != "OK":
                raise ConnectedMailError("Unable to remove source message")
            client.expunge()
            return {"moved": True, "uid": uid, "from": folder, "to": destination}
        finally:
            try:
                client.logout()
            except Exception:
                pass

    def delete_message(self, config, uid: str, folder: str) -> dict:
        client = self.imap(config)
        try:
            names = self.list_folder_names(client)
            trash = self.folder_for(names, "trash") or "Trash"
        finally:
            try:
                client.logout()
            except Exception:
                pass
        if folder.lower() != trash.lower():
            return self.move_message(config, uid, folder, trash)
        client = self.imap(config)
        try:
            self.select(client, folder, readonly=False)
            status, _ = client.uid("store", uid, "+FLAGS.SILENT", "(\\Deleted)")
            if status != "OK":
                raise ConnectedMailError("Unable to delete message")
            client.expunge()
            return {"deleted": True, "uid": uid, "folder": folder}
        finally:
            try:
                client.logout()
            except Exception:
                pass

    def attachment(
        self, config, uid: str, folder: str, index: int
    ) -> tuple[str, str, bytes]:
        from email import policy
        from email.parser import BytesParser

        client = self.imap(config)
        try:
            self.select(client, folder, readonly=True)
            raw, _ = self.fetch_raw(client, uid, mark_seen=False)
            parsed = BytesParser(policy=policy.default).parsebytes(raw)
            candidates = [
                part
                for part in parsed.walk()
                if part.get_filename() or part.get_content_disposition() == "attachment"
            ]
            if index < 0 or index >= len(candidates):
                raise ConnectedMailError("Attachment was not found")
            part = candidates[index]
            return (
                part.get_filename() or f"attachment-{index + 1}",
                part.get_content_type(),
                part.get_payload(decode=True) or b"",
            )
        finally:
            try:
                client.logout()
            except Exception:
                pass


def _logout(client) -> None:
    if client is None:
        return
    try:
        client.logout()
    except Exception:
        pass


def read_message(
    config, uid: str, folder: str, *, connect, select, fetch_raw, message_json
) -> dict:
    """Read a message independently from the best-effort Seen flag update.

    Some external providers allow read-only fetches but reject or behave
    differently for writable SELECT/RFC822 fetches. A failure to update
    ``\\Seen`` must never prevent the user from reading a message.
    """
    reader = connect(config)
    try:
        select(reader, folder, readonly=True)
        raw, meta = fetch_raw(reader, uid, mark_seen=False)
        row = message_json(uid, raw, meta, include_body=True)
    finally:
        _logout(reader)

    if row.get("seen"):
        return row

    writer = None
    try:
        writer = connect(config)
        select(writer, folder, readonly=False)
        status, _ = writer.uid("store", uid, "+FLAGS.SILENT", "(\\Seen)")
        if status == "OK":
            row["seen"] = True
    except (ExternalWebmailError, imaplib.IMAP4.error, OSError):
        # The content has already been fetched successfully. Provider-specific
        # write restrictions or transient Seen-flag failures must not turn a
        # successful read into an "Unable to open message" error.
        pass
    finally:
        _logout(writer)

    return row
