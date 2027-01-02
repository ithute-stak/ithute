"""Only this runtime's explicitly authorized jobs may reach a transport."""

import json
from uuid import uuid4

from fastapi import HTTPException

from ..persistence.models import MailboxStorageType, ScheduledMail
from ..persistence.repositories import MailboxRepository


class Authority:
    prefix = "imail-job-v1:"

    def __init__(self, encrypt, decrypt, *, invoices=False):
        self.invoices = invoices
        self.encrypt = encrypt
        self.decrypt = decrypt

    def eligible(self):
        # An interrupted SMTP command may already have delivered. Do not
        # automatically reclaim an ambiguous send or a copied platform row.
        return (
            ScheduledMail.status == "queued"
        ) & ScheduledMail.auth_secret_encrypted.startswith(self.prefix)

    def scope(self, row, mailbox):
        return [
            str(row.id),
            str(mailbox.tenant_id),
            str(mailbox.id),
            mailbox.address,
            mailbox.password_changed_at.timestamp(),
            str(row.connected_account_id),
        ]

    def seal(self, row, mailbox, password):
        if any(
            (
                (a.get("invoice_id") or a.get("invoice_revision"))
                and not a.get("invoice_ticket")
            )
            or (
                a.get("invoice_ticket")
                and (not self.invoices or row.connected_account_id)
            )
            for a in row.attachments_json
        ):
            raise HTTPException(
                409, "Schedule invoices through the issuing Accounting service"
            )
        if row.id is None:
            row.id = uuid4()
        secret = None if row.connected_account_id else password
        row.auth_secret_encrypted = self.prefix + self.encrypt(
            json.dumps([self.scope(row, mailbox), secret])
        )

    def verify(self, db, row, mailbox):
        if mailbox.storage_type != MailboxStorageType.internal:
            raise PermissionError
        scope, password = json.loads(
            self.decrypt(row.auth_secret_encrypted.removeprefix(self.prefix))
        )
        if scope != self.scope(row, mailbox):
            raise PermissionError
        MailboxRepository(db, mailbox.tenant_id, mailbox.id, row.connected_account_id)
        return password
