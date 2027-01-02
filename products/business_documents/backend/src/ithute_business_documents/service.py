"""Standalone composition. Secrets, sessions and integration ports belong to the caller."""

from functools import partial

from ithute_document_engine import (
    accounting,
    archive,
    documents,
    payroll,
    reminders,
    reports,
)
from ithute_document_engine.contracts import Accounting
from .storage import Owner, Status, tables, entries


class Store(archive.Archive):
    balance = staticmethod(archive.balance)
    local_today = staticmethod(archive.local_today)
    Document = documents.Document
    Employee = archive.Employee


class BusinessDocuments:
    def __init__(
        self,
        *,
        sessions,
        encrypt,
        decrypt,
        digest,
        worker_url,
        ledger: Accounting | None = None,
        relay=None,
    ):
        self.sessions = sessions
        totals = partial(documents.totals, worker_url=worker_url)
        self.render = partial(documents.render, totals=totals)
        self.store = Store(
            *tables,
            Owner,
            Status,
            encrypt,
            decrypt,
            digest,
            self.render,
            totals,
            archive.local_today,
        )
        self.ledger = (
            ledger
            if ledger is not None
            else accounting.MailboxAccounting(
                entries, decrypt, encrypt, digest, reports, self.store
            )
        )
        self.reports = reports.Reports(self.store)
        self.payroll = payroll.PayrollReport(self.store, reports, decrypt)
        self.reminders = (
            reminders.Reminders(
                self.store, Owner, Status, encrypt, decrypt, sessions, relay
            )
            if relay is not None
            else None
        )
