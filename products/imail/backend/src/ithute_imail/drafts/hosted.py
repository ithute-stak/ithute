import base64
import imaplib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid

import redis

from .identity import (
    DraftVersion,
    require_uidplus,
    verify_active_draft,
    verify_replacement_target,
    retire_replaced_draft,
    retire_verified_draft,
)
from .locking import DraftLockUnavailable
from .mime import _draft_invoice_metadata, _draft_pdf, _editable_draft

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DraftService:
    """Hosted draft lifecycle using the active mailbox and lock providers."""

    error: type[Exception]
    imap: Callable
    select: Callable
    ensure_folder: Callable
    fetch_raw: Callable
    close_imap: Callable
    redis: Callable
    draft_replacement_lock: Callable
    sanitize_html: Callable
    sender_header: Callable
    publish_mailbox_change: Callable

    def restore_draft(
        self, address: str, password: str, uid: int, message_id: str
    ) -> dict:

        client = self.imap(address, password)
        try:
            self.select(client, "Drafts", readonly=True)
            require_uidplus(client)
            _, values = client.response("UIDVALIDITY")
            if (
                not values
                or not isinstance(values[0], bytes)
                or not values[0].isdigit()
            ):
                raise ValueError("Missing folder generation")
            revision = DraftVersion(int(values[0]), uid)
            verify_active_draft(client, revision)
            raw, _ = self.fetch_raw(client, str(uid), mark_seen=False)
            draft = _editable_draft(raw, message_id)
            draft["body_html"] = self.sanitize_html(draft["body_html"])
            return {**draft, "uid": uid, "uidvalidity": revision.uidvalidity}
        finally:
            self.close_imap(client)

    def retire_sent_draft(
        self, address: str, password: str, uidvalidity: int, uid: int
    ) -> bool:
        """Cleanup after SMTP success must never turn into a send retry."""

        try:
            version = DraftVersion(uidvalidity, uid)
            with self.draft_replacement_lock(
                self.redis(), address, uidvalidity, uid
            ) as lock:
                client = self.imap(address, password)
                try:
                    self.select(client, "Drafts")
                    lock.extend(300, replace_ttl=True)
                    retired = retire_verified_draft(client, version)
                    if retired:
                        try:
                            self.publish_mailbox_change(address, "changed")
                        except Exception:
                            logger.warning("Sent draft removed but notification failed")
                    return retired
                finally:
                    self.close_imap(client)
        except Exception:
            return False

    def save_draft(
        self,
        address: str,
        password: str,
        to: list[str],
        cc: list[str],
        subject: str,
        body_text: str,
        *,
        bcc: list[str] | None = None,
        body_html: str = "",
        attachments: list[dict] | None = None,
        previous_version: tuple[int, int] | None = None,
    ) -> dict:
        if previous_version is None:
            return self._save_draft(
                address,
                password,
                to,
                cc,
                subject,
                body_text,
                bcc=bcc,
                body_html=body_html,
                attachments=attachments,
            )
        try:
            version = DraftVersion(*previous_version)
            with self.draft_replacement_lock(
                self.redis(), address, version.uidvalidity, version.uid
            ) as lock:
                return self._save_draft(
                    address,
                    password,
                    to,
                    cc,
                    subject,
                    body_text,
                    bcc=bcc,
                    body_html=body_html,
                    attachments=attachments,
                    previous_version=previous_version,
                    replacement_lock=lock,
                )
        except (DraftLockUnavailable, ValueError) as exc:
            raise self.error(str(exc)) from exc

    def _save_draft(
        self,
        address: str,
        password: str,
        to: list[str],
        cc: list[str],
        subject: str,
        body_text: str,
        *,
        bcc: list[str] | None = None,
        body_html: str = "",
        attachments: list[dict] | None = None,
        previous_version: tuple[int, int] | None = None,
        replacement_lock=None,
    ) -> dict:
        msg = EmailMessage()
        msg["From"] = self.sender_header(address)
        if to:
            msg["To"] = ", ".join(to)
        if cc:
            msg["Cc"] = ", ".join(cc)
        if bcc:
            msg["Bcc"] = ", ".join(bcc)
        msg["Subject"] = subject
        msg["Date"] = format_datetime(datetime.now(timezone.utc))
        msg["Message-ID"] = make_msgid(domain=address.split("@", 1)[-1])
        if body_text.endswith("\n"):
            msg["X-iMail-Trailing-Newline"] = "yes"
        msg.set_content(body_text)
        if body_html:
            msg.add_alternative(body_html, subtype="html")
        total = 0
        for item in attachments or []:
            try:
                payload = base64.b64decode(
                    str(item.get("content_b64", "")), validate=True
                )
            except (ValueError, TypeError) as exc:
                raise self.error("Attachment data is invalid") from exc
            total += len(payload)
            if total > 15 * 1024 * 1024:
                raise self.error("Total attachment size exceeds 15 MB")
            filename = str(item.get("filename") or "attachment")[:255]
            is_pdf = _draft_pdf(filename, payload, str(item.get("content_type") or ""))
            msg.add_attachment(
                payload,
                maintype="application",
                subtype="pdf" if is_pdf else "octet-stream",
                filename=filename,
            )
            _draft_invoice_metadata(msg.get_payload()[-1], item)
        client = self.imap(address, password)
        try:
            previous = (
                DraftVersion(*previous_version)
                if previous_version is not None
                else None
            )
            self.ensure_folder(client, "Drafts")
            if previous is not None:
                self.select(client, "Drafts")
                try:
                    verify_replacement_target(client, previous)
                except ValueError as exc:
                    raise self.error(str(exc)) from exc
            if replacement_lock is not None:
                try:
                    replacement_lock.extend(300, replace_ttl=True)
                except redis.RedisError as exc:
                    raise self.error(
                        "Draft replacement lock expired or unavailable"
                    ) from exc
            status, _ = client.append(
                "Drafts",
                "\\Draft",
                imaplib.Time2Internaldate(datetime.now().timestamp()),
                msg.as_bytes(),
            )
            if status != "OK":
                raise self.error("Unable to save draft")
            result = {
                "saved": True,
                "message_id": msg["Message-ID"],
                "folder": "Drafts",
            }
            # UIDPLUS is optional; legacy clients can still save without it.
            version = None
            if hasattr(client, "response"):
                _, values = client.response("APPENDUID")
                if values and isinstance(values[0], bytes):
                    try:
                        version = DraftVersion.from_appenduid(values[0])
                    except ValueError:
                        pass
                    else:
                        result["uid"] = version.uid
                        result["uidvalidity"] = version.uidvalidity
            if previous is not None:
                result["previous_retired"] = False
                if version is not None:
                    try:
                        self.select(client, "Drafts")
                        if replacement_lock is not None:
                            replacement_lock.extend(300, replace_ttl=True)
                        result["previous_retired"] = retire_replaced_draft(
                            client, previous, version
                        )
                    except (
                        ValueError,
                        self.error,
                        imaplib.IMAP4.error,
                        OSError,
                        redis.RedisError,
                    ):
                        # The new draft is saved; report incomplete cleanup explicitly.
                        pass
            try:
                self.publish_mailbox_change(address, "changed")
            except redis.RedisError:
                # Notification failure must not obscure a successful IMAP append.
                pass
            return result
        finally:
            self.close_imap(client)
