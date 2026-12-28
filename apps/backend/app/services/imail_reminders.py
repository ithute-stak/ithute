from app.services.mail_business import reminders as reminders_business
from app.core.security import decrypt_secret, encrypt_secret
from app.db.session import SessionLocal
from app.models.mail import Mailbox, MailboxStatus
from app.services import imail_archive as store, transactional_mail
from datetime import datetime

Preference = reminders_business.Preference
activation_date = reminders_business.activation_date
enabled = reminders_business.enabled


def _business_service():
    return reminders_business.Reminders(
        store=store,
        Mailbox=Mailbox,
        MailboxStatus=MailboxStatus,
        encrypt_secret=encrypt_secret,
        decrypt_secret=decrypt_secret,
        SessionLocal=SessionLocal,
        transactional_mail=transactional_mail,
    )


def configure(db, mailbox, entry_id, preference):
    return _business_service().configure(db, mailbox, entry_id, preference)


def _locked(db, entry_id):
    return _business_service()._locked(db, entry_id)


def _save(db, row, data, event):
    # Keep financial revisions unchanged and preserve concurrent updates.
    return _business_service()._save(db, row, data, event)


def _recipient(db, row, data):
    return _business_service()._recipient(db, row, data)


def _content(source, data, stage):
    return _business_service()._content(source, data, stage)


def _stage(data, now, start):
    return _business_service()._stage(data, now, start)


def _candidate(data, now, start):
    return _business_service()._candidate(data, now, start)


def _process(db, entry_id, now, start):
    return _business_service()._process(db, entry_id, now, start)


def process_reminders(start, clock=lambda: datetime.now(store.LOCAL)):
    return _business_service().process_reminders(start, clock)


def _loop():
    return _business_service()._loop()


def start_worker():
    return _business_service().start_worker()
