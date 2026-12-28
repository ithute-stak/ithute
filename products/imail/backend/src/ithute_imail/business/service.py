"""Application-local Business Workspace composition on the iMail database."""

from types import SimpleNamespace

from ..persistence import models
from ..standalone.runtime import digest
from . import (
    accounting,
    archive,
    checkout,
    documents,
    payroll,
    reminders,
    reports,
    routes,
)
from .contracts import Accounting


class Archive(archive.Archive):
    Category = archive.Category
    BrandChoice = archive.BrandChoice
    Save = archive.Save
    MonthlyPayslip = archive.MonthlyPayslip
    PayrollReview = archive.PayrollReview
    PayrollMonth = archive.PayrollMonth
    PayrollDelivery = archive.PayrollDelivery
    Payment = archive.Payment
    Reversal = archive.Reversal
    Repeat = archive.Repeat
    Assignment = archive.Assignment
    Decision = archive.Decision
    Document = documents.Document
    Employee = archive.Employee
    LOCAL = archive.LOCAL
    local_today = staticmethod(archive.local_today)
    balance = staticmethod(archive.balance)


class Documents:
    Document = documents.Document
    Line = documents.Line
    payment_receipt = staticmethod(documents.payment_receipt)

    def __init__(self, url):
        self.url = url

    def totals(self, doc):
        return documents.totals(doc, worker_url=self.url)

    def render(self, doc, sender, *, draft=False):
        return documents.render(doc, sender, totals=self.totals, draft=draft)


class ReminderService(reminders.Reminders):
    Preference = reminders.Preference


class Reports(reports.Reports):
    Selection = reports.Selection


class Payroll(payroll.PayrollReport):
    Selection = payroll.Selection


class Business:
    def __init__(
        self,
        database,
        encrypt,
        decrypt,
        worker_url,
        relay,
        ledger: Accounting | None = None,
    ):
        self.database = database
        self.docs = Documents(worker_url)
        self.store = Archive(
            models.documents,
            models.series,
            models.receivables,
            models.activity,
            models.reviews,
            models.Mailbox,
            models.MailboxStatus,
            encrypt,
            decrypt,
            digest,
            self.docs.render,
            self.docs.totals,
            archive.local_today,
        )
        self.ledger = (
            ledger
            if ledger is not None
            else accounting.MailboxAccounting(
                models.entries, decrypt, encrypt, digest, reports, self.store
            )
        )
        self.reminders = ReminderService(
            self.store,
            models.Mailbox,
            models.MailboxStatus,
            encrypt,
            decrypt,
            database.sessions,
            relay,
        )
        self.reports = Reports(self.store)
        self.payroll = Payroll(self.store, reports, decrypt)
        self.checkout = checkout.bind(
            Base=models.Base,
            Mailbox=models.Mailbox,
            MailboxStatus=models.MailboxStatus,
            SessionLocal=database.sessions,
            docs=self.docs,
            push_lifespan=None,
            store=self.store,
        )

    def prepare(self, db, *, sender_address, **kwargs):
        owner = self.store.owner(db, sender_address)
        return db.get(models.Mailbox, owner), SimpleNamespace(public_dict=dict)

    def install(self, router, settings, credentials, send):
        routes.bind(
            router=router,
            settings=settings,
            get_db=self.database.get_db,
            _scoped_credentials=credentials,
            prepare_first_contact=self.prepare,
            decorate_first_contact_text=lambda value, _: value,
            decorate_first_contact_html=lambda value, _: value,
            record_successful_send=lambda *a, **kw: None,
            send_rich_message=send,
            imail_archive=self.store,
            imail_accounting=self.ledger,
            imail_ipay=self.checkout,
            imail_payroll_report=self.payroll,
            imail_reminders=self.reminders,
            imail_reports=self.reports,
            ithute_docs=self.docs,
        )
