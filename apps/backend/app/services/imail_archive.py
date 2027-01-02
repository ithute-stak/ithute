from app.services.mail_business import archive as archive_business
from app.core.security import decrypt_secret, encrypt_secret, hash_token
from app.db.session import Base
from app.models.mail import Mailbox, MailboxStatus
from app.services.ithute_docs import (
    PrintDetails,
    Stationery,
    Layout,
    Line,
    ShortText,
    render,
    Document,
    KINDS,
    Label,
    Money,
    logo_image,
    totals,
)

Category = archive_business.Category
DirectoryEntry = archive_business.DirectoryEntry
RecurringItem = archive_business.RecurringItem
allowance_label = archive_business.allowance_label
tax_label = archive_business.tax_label
Employee = archive_business.Employee
MonthlyPayslip = archive_business.MonthlyPayslip
Profile = archive_business.Profile
Save = archive_business.Save
BrandChoice = archive_business.BrandChoice
resident_paye = archive_business.resident_paye
payroll_lines = archive_business.payroll_lines
Payment = archive_business.Payment
balance = archive_business.balance
LOCAL = archive_business.LOCAL
local_today = archive_business.local_today
Reversal = archive_business.Reversal
Repeat = archive_business.Repeat
following_month = archive_business.following_month
Assignment = archive_business.Assignment
Decision = archive_business.Decision
PayrollMonth = archive_business.PayrollMonth
PayrollReview = archive_business.PayrollReview
PayrollDelivery = archive_business.PayrollDelivery
archive, series, ledger, activity, reviews = archive_business.register_tables(
    Base.metadata
)


def _business_service():
    return archive_business.Archive(
        archive=archive,
        series=series,
        ledger=ledger,
        activity=activity,
        reviews=reviews,
        Mailbox=Mailbox,
        MailboxStatus=MailboxStatus,
        encrypt_secret=encrypt_secret,
        decrypt_secret=decrypt_secret,
        hash_token=hash_token,
        render=render,
        totals=totals,
        today=local_today,
    )


def owner(db, address):
    return _business_service().owner(db, address)


def preferences(db, mailbox, *, lock=False):
    return _business_service().preferences(db, mailbox, lock=lock)


def default_profile(db, mailbox, company=None):
    return _business_service().default_profile(db, mailbox, company)


def branded_copy(db, mailbox, source):
    return _business_service().branded_copy(db, mailbox, source)


def choose_brand(db, mailbox, choice):
    return _business_service().choose_brand(db, mailbox, choice)


def listing(db, mailbox, category, offset, search="", kind=""):
    return _business_service().listing(db, mailbox, category, offset, search, kind)


def read(db, mailbox, entry_id):
    return _business_service().read(db, mailbox, entry_id)


def autosave_invoice(db, mailbox, doc, entry_id, revision, draft_key):
    # The client keeps this key across retries until the first response arrives.
    return _business_service().autosave_invoice(
        db, mailbox, doc, entry_id, revision, draft_key
    )


def save(db, mailbox, request, *, commit=True, create_id=None):
    return _business_service().save(
        db, mailbox, request, commit=commit, create_id=create_id
    )


def employer_brand(db, mailbox, company):
    return _business_service().employer_brand(db, mailbox, company)


def monthly_payslip(db, mailbox, request, *, preview=False):
    return _business_service().monthly_payslip(db, mailbox, request, preview=preview)


def next_reference(db, mailbox, doc):
    return _business_service().next_reference(db, mailbox, doc)


def locked(db, mailbox, entry_id, revision):
    return _business_service().locked(db, mailbox, entry_id, revision)


def persist(db, mailbox, entry_id, revision, data, action):
    return _business_service().persist(db, mailbox, entry_id, revision, data, action)


def record(db, mailbox, entry_id, payment):
    return _business_service().record(db, mailbox, entry_id, payment)


def repeat(db, mailbox, entry_id, request):
    return _business_service().repeat(db, mailbox, entry_id, request)


def invoice_status(data, today=None):
    return _business_service().invoice_status(data, today)


def dashboard(db, mailbox):
    return _business_service().dashboard(db, mailbox)


def log_event(db, mailbox, action, entry_id, revision, actor=None):
    return _business_service().log_event(db, mailbox, action, entry_id, revision, actor)


def history(db, mailbox, offset):
    return _business_service().history(db, mailbox, offset)


def reviewer_id(db, mailbox, address):
    return _business_service().reviewer_id(db, mailbox, address)


def assign(db, mailbox, entry_id, assignment):
    return _business_service().assign(db, mailbox, entry_id, assignment)


def colleagues(mailbox):
    return _business_service().colleagues(mailbox)


def review_queue(db, mailbox):
    return _business_service().review_queue(db, mailbox)


def assigned_source(db, mailbox, entry_id, revision):
    return _business_service().assigned_source(db, mailbox, entry_id, revision)


def decide(db, mailbox, entry_id, decision):
    return _business_service().decide(db, mailbox, entry_id, decision)


def review_preview(db, mailbox, entry_id, revision):
    return _business_service().review_preview(db, mailbox, entry_id, revision)


def invoice_ticket(address, doc, pdf_base64, saved=None):
    return _business_service().invoice_ticket(address, doc, pdf_base64, saved)


def stage_invoices(db, mailbox, address, attachments):
    return _business_service().stage_invoices(db, mailbox, address, attachments)


def receipt_entry(db, mailbox, entry_id, index, *, lock=False):
    return _business_service().receipt_entry(db, mailbox, entry_id, index, lock=lock)


def receipt_customer(db, mailbox, source):
    return _business_service().receipt_customer(db, mailbox, source)


def receipt_status(db, row, data, payment, status):
    # Delivery metadata must not advance the financial revision or overwrite another payment.
    return _business_service().receipt_status(db, row, data, payment, status)


def customer_email(db, mailbox, source):
    return _business_service().customer_email(db, mailbox, source)


def payroll_staff(db, mailbox):
    return _business_service().payroll_staff(db, mailbox)


def payroll_roster(db, mailbox, month):
    return _business_service().payroll_roster(db, mailbox, month)


def payroll_review(db, mailbox, payload, address):
    return _business_service().payroll_review(db, mailbox, payload, address)


def payroll_sent(db, mailbox, marker, event):
    return _business_service().payroll_sent(db, mailbox, marker, event)
