"""TLS-only provider connections. Use the existing public-host and port policy."""

import imaplib
import smtplib
import ssl
from contextlib import suppress
from email.utils import formataddr
from functools import partial

from ..auth.external import MAX_ATTACHMENT_BYTES
from ..compose.providers import ProviderSender, attachment_rows
from ..drafts import append_plain
from ..inbox import providers as inbox
from .oauth import xoauth2_bytes, xoauth2_smtp_value


def sender(config):
    return (
        formataddr((config.display_name, config.address))
        if config.display_name
        else config.address
    )


class Provider:
    def __init__(self, settings, public_host, *, connected=False):
        self.timeout = settings.webmail_transport_timeout_seconds
        self.public_host = public_host
        self.error = (
            inbox.ConnectedMailError if connected else inbox.ExternalWebmailError
        )
        mailbox = inbox.ConnectedMailbox if connected else inbox.ExternalMailbox
        self.mailbox = mailbox(
            imap=self.imap,
            select=inbox._select,
            fetch_raw=inbox._fetch_raw,
            message_json=inbox._message_json,
            ensure_folder=inbox._ensure_folder,
            folder_for=inbox._folder_for,
            list_folder_names=inbox._list_folder_names,
        )
        self.outgoing = ProviderSender(
            error=self.error,
            label="connected-account" if connected else "external",
            sender=sender,
            attachment_rows=self.attachments,
            smtp=self.smtp,
            imap=self.imap,
            list_folder_names=inbox._list_folder_names,
            folder_for=inbox._folder_for,
            ensure_folder=inbox._ensure_folder,
        )
        self.read = partial(
            inbox.read_message,
            connect=self.imap,
            select=inbox._select,
            fetch_raw=inbox._fetch_raw,
            message_json=inbox._message_json,
        )

    def attachments(self, rows):
        return attachment_rows(rows, self.error, MAX_ATTACHMENT_BYTES)

    def draft(self, config, to, cc, subject, body_text):
        return append_plain(
            config,
            to,
            cc,
            subject,
            body_text,
            sender=sender,
            imap=self.imap,
            folder_names=inbox._list_folder_names,
            folder_for=inbox._folder_for,
            ensure_folder=inbox._ensure_folder,
            failure=self.error("Unable to save draft"),
        )

    def imap(self, config):
        client = None
        try:
            self.public_host(config.imap_host, config.imap_port)
            context = ssl.create_default_context()
            if config.imap_security == "ssl":
                client = imaplib.IMAP4_SSL(
                    config.imap_host,
                    config.imap_port,
                    ssl_context=context,
                    timeout=self.timeout,
                )
            else:
                client = imaplib.IMAP4(
                    config.imap_host, config.imap_port, timeout=self.timeout
                )
                client.starttls(ssl_context=context)
            if getattr(config, "auth_type", "") == "oauth":
                client.authenticate(
                    "XOAUTH2",
                    lambda _: xoauth2_bytes(config.username, config.access_token),
                )
            else:
                client.login(config.username, config.password)
            return client
        except (imaplib.IMAP4.error, OSError, inbox.ExternalWebmailError) as exc:
            if client:
                with suppress(OSError, imaplib.IMAP4.error):
                    client.shutdown()
            raise self.error("IMAP authentication or connection failed") from exc

    def smtp(self, config):
        client = None
        try:
            self.public_host(config.smtp_host, config.smtp_port)
            context = ssl.create_default_context()
            if config.smtp_security == "ssl":
                client = smtplib.SMTP_SSL(
                    config.smtp_host,
                    config.smtp_port,
                    context=context,
                    timeout=self.timeout,
                )
            else:
                client = smtplib.SMTP(
                    config.smtp_host, config.smtp_port, timeout=self.timeout
                )
                client.ehlo()
                client.starttls(context=context)
            client.ehlo()
            if getattr(config, "auth_type", "") == "oauth":
                status, detail = client.docmd(
                    "AUTH",
                    "XOAUTH2 "
                    + xoauth2_smtp_value(config.username, config.access_token),
                )
                if status != 235:
                    raise smtplib.SMTPAuthenticationError(status, detail)
            else:
                client.login(config.username, config.password)
            return client
        except (OSError, inbox.ExternalWebmailError) as exc:
            if client:
                client.close()
            raise self.error("SMTP authentication or connection failed") from exc
