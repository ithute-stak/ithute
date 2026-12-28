from app.services.mail_business import reports as reports_business
from app.services.imail_pdf import BusinessPDF
from app.services import imail_archive as store

BUCKETS = reports_business.BUCKETS
METRICS = reports_business.METRICS
Selection = reports_business.Selection
identity = reports_business.identity
summarize = reports_business.summarize
pdf = reports_business.pdf
spreadsheet = reports_business.spreadsheet
file_result = reports_business.file_result


def _business_service():
    return reports_business.Reports(
        store=store,
    )


def generate(db, mailbox, selection):
    return _business_service().generate(db, mailbox, selection)


def credit_note(db, mailbox, entry_id, index):
    return _business_service().credit_note(db, mailbox, entry_id, index)
