"""Mailbox accounting and checkout operations supplied to the workspace."""

from typing import Protocol
from uuid import UUID

from sqlalchemy.orm import Session

from .accounting import Entry, Period


class Accounting(Protocol):
    def post(self, db: Session, mailbox: UUID, entry: Entry) -> dict: ...
    def generate(self, db: Session, mailbox: UUID, period: Period) -> dict: ...
    def purchase_order(self, db: Session, mailbox: UUID, key: UUID) -> dict: ...


class Checkout(Protocol):
    def execute(
        self, db: Session, mailbox: UUID, entry_id: UUID, payload: object
    ) -> dict: ...
    def document(
        self, db: Session, mailbox: UUID, entry_id: UUID, file_kind: str
    ) -> dict: ...
