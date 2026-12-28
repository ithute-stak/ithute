"""Delivery for hosted mailboxes. SMTP acceptance precedes best-effort Sent storage."""

import base64
import html
import imaplib
import logging
import re
import smtplib
import ssl
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid

from ..settings.storage import SignatureStore as SignatureStore
from .markup import (
    WebmailError,
    sanitize_html,
    sanitize_signature_html,
    add_picture_body,
    _attachment_payloads,
    _plain_signature,
)

logger = logging.getLogger(__name__)


def append_sent(
    publish_mail_event, client: imaplib.IMAP4, address: str, message: EmailMessage
) -> None:
    """Notify all open sessions only after IMAP confirms the Sent copy."""
    status, _ = client.append(
        "Sent",
        "\\Seen",
        imaplib.Time2Internaldate(datetime.now().timestamp()),
        message.as_bytes(),
    )
    if status != "OK":
        logger.warning("IMAP did not confirm the Sent copy after SMTP delivery")
        return

    # Both browser clients consume mailbox.changed and fetch authenticated
    # rows. Publish before logout and contact learning, without message data.
    publish_mail_event(address, "mailbox.changed", {"folder": "Sent"})


@dataclass(frozen=True)
class HostedSender:
    timeout: Callable
    sender_header: Callable
    tls_context: Callable
    imap: Callable
    ensure_folder: Callable
    append_sent: Callable


@dataclass(frozen=True)
class PlainSender(HostedSender):
    mail_transport: Callable
    close_imap: Callable

    def send_message(
        self,
        address: str,
        password: str,
        to: list[str],
        cc: list[str],
        bcc: list[str],
        subject: str,
        body_text: str,
        attachments: list[dict] | None = None,
        in_reply_to: str = "",
        references: str = "",
        request_read_receipt: bool = False,
    ) -> dict:
        msg = EmailMessage()
        msg["From"] = self.sender_header(address)
        msg["To"] = ", ".join(to)
        if cc:
            msg["Cc"] = ", ".join(cc)
        msg["Subject"] = subject
        msg["Date"] = format_datetime(datetime.now(timezone.utc))
        msg["Message-ID"] = make_msgid(domain=address.split("@", 1)[-1])
        if request_read_receipt:
            msg["Disposition-Notification-To"] = address
        if in_reply_to:
            msg["In-Reply-To"] = in_reply_to[:998]
        if references:
            msg["References"] = references[:4000]
        msg.set_content(body_text)

        total_attachment_bytes = 0
        for item in attachments or []:
            try:
                payload = base64.b64decode(
                    str(item.get("content_b64", "")), validate=True
                )
            except Exception as exc:
                raise WebmailError("Attachment data is invalid") from exc
            total_attachment_bytes += len(payload)
            if total_attachment_bytes > 15 * 1024 * 1024:
                raise WebmailError("Total attachment size exceeds 15 MB")
            content_type = str(item.get("content_type") or "application/octet-stream")
            maintype, _, subtype = content_type.partition("/")
            if not subtype:
                maintype, subtype = "application", "octet-stream"
            filename = str(item.get("filename") or "attachment")[:255]
            msg.add_attachment(
                payload, maintype=maintype, subtype=subtype, filename=filename
            )

        recipients = [*to, *cc, *bcc]
        transport = self.mail_transport(address)
        try:
            with smtplib.SMTP(
                transport["smtp_host"], transport["smtp_port"], timeout=self.timeout()
            ) as smtp:
                smtp.ehlo()
                smtp.starttls(context=self.tls_context())
                smtp.ehlo()
                smtp.login(address, password)
                smtp.send_message(msg, from_addr=address, to_addrs=recipients)
        except (smtplib.SMTPException, OSError, ssl.SSLError) as exc:
            raise WebmailError("Unable to send message") from exc

        try:
            client = self.imap(address, password)
            try:
                self.ensure_folder(client, "Sent")
                self.append_sent(client, address, msg)
            finally:
                self.close_imap(client)
        except Exception:
            # A post-delivery failure must never requeue an accepted message.
            logger.warning("Sent copy or notification unavailable after SMTP delivery")
        return {
            "sent": True,
            "message_id": msg["Message-ID"],
            "recipients": len(recipients),
            "attachments": len(attachments or []),
        }


@dataclass(frozen=True)
class RichSender(HostedSender):
    smtp_endpoint: Callable
    signature: Callable
    learn_contacts_from_headers: Callable

    def send_rich_message(
        self,
        address: str,
        password: str,
        to: list[str],
        cc: list[str],
        bcc: list[str],
        subject: str,
        body_text: str,
        body_html: str,
        signature_html: str = "",
        attachments: list[dict] | None = None,
        in_reply_to: str = "",
        references: str = "",
        request_read_receipt: bool = False,
    ) -> dict:
        msg = EmailMessage()
        msg["From"] = self.sender_header(address)
        msg["To"] = ", ".join(to)
        if cc:
            msg["Cc"] = ", ".join(cc)
        msg["Subject"] = subject
        msg["Date"] = format_datetime(datetime.now(timezone.utc))
        msg["Message-ID"] = make_msgid(domain=address.split("@", 1)[-1])
        if request_read_receipt:
            msg["Disposition-Notification-To"] = address
        if in_reply_to:
            msg["In-Reply-To"] = in_reply_to[:998]
        if references:
            msg["References"] = references[:4000]

        safe_html = sanitize_html(body_html)
        safe_signature = sanitize_signature_html(
            signature_html or self.signature(address)
        )
        plain_body = body_text or re.sub(r"<[^>]+>", " ", body_html or "")
        plain_sig = _plain_signature(safe_signature)
        plain = html.unescape(plain_body)
        if plain_sig:
            plain = f"{plain.rstrip()}\n\n{plain_sig}" if plain.strip() else plain_sig
        msg.set_content(plain)

        logo_count = 0
        if safe_html or safe_signature:
            logo_count = add_picture_body(
                msg, safe_html or f"<p>{html.escape(body_text)}</p>", safe_signature
            )

        attachment_rows = _attachment_payloads(attachments)
        for payload, maintype, subtype, filename in attachment_rows:
            msg.add_attachment(
                payload, maintype=maintype, subtype=subtype, filename=filename
            )

        recipients = [*to, *cc, *bcc]
        try:
            with smtplib.SMTP(*self.smtp_endpoint(), timeout=self.timeout()) as smtp:
                smtp.ehlo()
                smtp.starttls(context=self.tls_context())
                smtp.ehlo()
                smtp.login(address, password)
                smtp.send_message(msg, from_addr=address, to_addrs=recipients)
        except (smtplib.SMTPException, OSError, ssl.SSLError) as exc:
            raise WebmailError("Unable to send rich message") from exc

        try:
            client = self.imap(address, password)
            try:
                self.ensure_folder(client, "Sent")
                self.append_sent(client, address, msg)
            finally:
                client.logout()
        except Exception:
            # A post-delivery failure must never requeue an accepted message.
            logger.warning("Sent copy or notification unavailable after SMTP delivery")

        # Learn successful outgoing recipients immediately. A Redis preference-store
        # outage must never make a message that was already sent look unsuccessful.
        try:
            self.learn_contacts_from_headers(address, [*to, *cc, *bcc], "outgoing")
        except WebmailError:
            pass

        return {
            "sent": True,
            "message_id": msg["Message-ID"],
            "recipients": len(recipients),
            "attachments": len(attachment_rows),
            "html": bool(safe_html or safe_signature),
            "signature_images": logo_count,
        }
