"""Dedicated authenticated TLS submission for opted-in invoice reminders."""

import os
import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from types import SimpleNamespace

from sqlalchemy import select

from ..persistence.models import Mailbox, MailboxStatus, MailboxStorageType


@dataclass(frozen=True)
class ReminderRelay:
    host: str
    port: int
    username: str
    password: str = field(repr=False)

    @classmethod
    def configured(cls):
        login = os.getenv("IMAIL_REMINDER_SMTP_USER")
        password = os.getenv("IMAIL_REMINDER_SMTP_PASSWORD")
        if not login or not password:
            return None
        return cls(
            os.environ["IMAIL_SMTP_HOST"],
            int(os.getenv("IMAIL_SMTP_PORT", "587")),
            login,
            password,
        )

    def send_message(
        self, db, *, tenant_id, sender, recipients, subject, text_body, **kwargs
    ):
        owner = db.scalar(
            select(Mailbox.id).where(
                Mailbox.tenant_id == tenant_id,
                Mailbox.address == sender,
                Mailbox.status == MailboxStatus.active,
                Mailbox.storage_type == MailboxStorageType.internal,
            )
        )
        if owner is None or len(recipients) != 1:
            raise ValueError("Invalid reminder scope")
        message = EmailMessage()
        message["From"] = sender
        message["To"] = recipients[0]
        message["Subject"] = subject
        message.set_content(text_body)
        with smtplib.SMTP(self.host, self.port, timeout=20) as client:
            client.starttls(context=ssl.create_default_context())
            client.login(self.username, self.password)
            if client.send_message(message, from_addr=sender, to_addrs=recipients):
                raise RuntimeError("Reminder refused")
        return SimpleNamespace(status="queued")
