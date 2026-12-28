from app.services.mail_business import accounting as accounting_business
from app.core.security import decrypt_secret, encrypt_secret, hash_token
from app.db.session import Base
from app.services import imail_archive as store, imail_reports as reports
from app.services.ithute_docs import Label, Money

NAMES = accounting_business.NAMES
ZERO = accounting_business.ZERO
Entry = accounting_business.Entry
Period = accounting_business.Period
entries = accounting_business.register_tables(Base.metadata)


def _business_service():
    return accounting_business.MailboxAccounting(
        entries=entries,
        decrypt_secret=decrypt_secret,
        encrypt_secret=encrypt_secret,
        hash_token=hash_token,
        reports=reports,
        store=store,
    )


def unpack(row):
    return _business_service().unpack(row)


def owned(mailbox):
    return _business_service().owned(mailbox)


def post(db, mailbox, entry):
    return _business_service().post(db, mailbox, entry)


def summarize(invoices, records, start, end):
    return _business_service().summarize(invoices, records, start, end)


def generate(db, mailbox, period):
    return _business_service().generate(db, mailbox, period)


def purchase_order(db, mailbox, key):
    return _business_service().purchase_order(db, mailbox, key)
