"""Connected accounts and external plain-text delivery."""

import base64
import imaplib
import smtplib
import ssl
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid

from .markup import WebmailError, add_picture_body, sanitize_html


def attachment_rows(attachments, error, max_bytes) -> list[tuple[bytes, str, str, str]]:
    rows = []
    total = 0
    for item in attachments or []:
        try:
            payload = base64.b64decode(
                str(item.get("content_b64") or ""), validate=True
            )
        except Exception as exc:
            raise error("Attachment data is invalid") from exc
        total += len(payload)
        if total > max_bytes:
            raise error("Total attachment size exceeds 15 MB")
        content_type = str(
            item.get("content_type") or "application/octet-stream"
        ).split(";", 1)[0]
        maintype, sep, subtype = content_type.partition("/")
        if not sep:
            maintype, subtype = "application", "octet-stream"
        filename = (
            str(item.get("filename") or "attachment")
            .replace("/", "_")
            .replace("\\", "_")[:255]
        )
        rows.append((payload, maintype, subtype, filename or "attachment"))
    return rows


@dataclass(frozen=True)
class ProviderSender:
    error: type[Exception]
    label: str
    sender: Callable
    attachment_rows: Callable
    smtp: Callable
    imap: Callable
    list_folder_names: Callable
    folder_for: Callable
    ensure_folder: Callable

    def send(
        self,
        config,
        *,
        to: list[str],
        cc: list[str],
        bcc: list[str],
        subject: str,
        body_text: str,
        body_html: str = "",
        attachments: list[dict] | None = None,
        in_reply_to: str = "",
        references: str = "",
    ) -> dict:
        msg = EmailMessage()
        msg["From"] = self.sender(config)
        msg["To"] = ", ".join(to)
        if cc:
            msg["Cc"] = ", ".join(cc)
        msg["Subject"] = subject
        msg["Date"] = format_datetime(datetime.now(timezone.utc))
        msg["Message-ID"] = make_msgid(domain=config.address.split("@", 1)[-1])
        if in_reply_to:
            msg["In-Reply-To"] = in_reply_to[:998]
        if references:
            msg["References"] = references[:4000]
        msg.set_content(body_text)
        if body_html:
            try:
                add_picture_body(msg, sanitize_html(body_html))
            except WebmailError as exc:
                raise self.error(str(exc)) from exc
        for payload, maintype, subtype, filename in self.attachment_rows(attachments):
            msg.add_attachment(
                payload, maintype=maintype, subtype=subtype, filename=filename
            )

        smtp = self.smtp(config)
        try:
            smtp.send_message(msg, from_addr=config.address, to_addrs=[*to, *cc, *bcc])
        except (smtplib.SMTPException, OSError, ssl.SSLError) as exc:
            raise self.error(f"Unable to send {self.label} message") from exc
        finally:
            try:
                smtp.quit()
            except Exception:
                try:
                    smtp.close()
                except Exception:
                    pass

        try:
            client = self.imap(config)
            try:
                names = self.list_folder_names(client)
                sent = self.folder_for(names, "sent") or "Sent"
                self.ensure_folder(client, sent)
                client.append(
                    sent,
                    "\\Seen",
                    imaplib.Time2Internaldate(datetime.now().timestamp()),
                    msg.as_bytes(),
                )
            finally:
                client.logout()
        except Exception:
            pass
        return {"sent": True, "message_id": msg["Message-ID"]}
