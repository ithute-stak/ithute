from app.services.mail_business import payroll as payroll_business
from app.core.security import decrypt_secret
from app.services import imail_archive as store, imail_reports as reports

COLUMNS = payroll_business.COLUMNS
NOTE = payroll_business.NOTE
LEGACY = payroll_business.LEGACY
Selection = payroll_business.Selection
amounts = payroll_business.amounts


def _business_service():
    return payroll_business.PayrollReport(
        store=store,
        reports=reports,
        decrypt_secret=decrypt_secret,
    )


def records(db, mailbox, month):
    return _business_service().records(db, mailbox, month)


def generate(db, mailbox, selection):
    return _business_service().generate(db, mailbox, selection)
