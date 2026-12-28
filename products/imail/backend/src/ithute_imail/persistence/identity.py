"""Read the current hosted identity from the dedicated iMail database."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select

from .models import Mailbox, MailboxStatus, MailboxStorageType


@dataclass(frozen=True)
class Identity:
    tenant_id: UUID
    id: UUID
    password_changed_at: datetime
    storage_type: MailboxStorageType

    def stamp(self):
        return f"{self.tenant_id}/{self.id}/{self.password_changed_at.timestamp()}/{self.storage_type.value}"


class IdentityRepository:
    def __init__(self, database):
        self.database = database

    def active(self, address):
        with self.database.sessions() as db:
            row = db.execute(
                select(
                    Mailbox.tenant_id,
                    Mailbox.id,
                    Mailbox.password_changed_at,
                    Mailbox.storage_type,
                ).where(
                    Mailbox.address == address.lower(),
                    Mailbox.status == MailboxStatus.active,
                )
            ).one_or_none()
            # Remote storage nodes need an authorised node resolver. Never
            # submit their passwords to the default IMAP server.
            if row is None or row.storage_type != MailboxStorageType.internal:
                return None
            return Identity(*row)
