"""Ithute bindings and compatibility exports for iMail."""

import logging as logging
import threading as threading
import time as time
from datetime import datetime as datetime
from datetime import timedelta as timedelta
from datetime import timezone as timezone

from sqlalchemy import select as select

from app.core.security import decrypt_secret
from app.db.session import SessionLocal
from app.models import ConnectedMailAccount, Mailbox, MailboxStatus, ScheduledMail
from app.services import imail_archive, imail_reminders
from app.services.connected_mail import ConnectedMailError, config_for_account
from app.services.connected_mail import send_message as send_connected
from app.services.mail_workflows import bind_productivity_scheduler as _bind_scheduler
from app.services.webmail import retire_sent_draft
from app.services.webmail_polish import send_rich_message

_bound = _bind_scheduler(
    ConnectedMailAccount=ConnectedMailAccount,
    ConnectedMailError=ConnectedMailError,
    Mailbox=Mailbox,
    MailboxStatus=MailboxStatus,
    ScheduledMail=ScheduledMail,
    SessionLocal=lambda *args, **kwargs: SessionLocal(*args, **kwargs),
    config_for_account=lambda *args, **kwargs: config_for_account(*args, **kwargs),
    decrypt_secret=lambda *args, **kwargs: decrypt_secret(*args, **kwargs),
    retire_sent_draft=lambda *args, **kwargs: retire_sent_draft(*args, **kwargs),
    send_connected=send_connected,
    send_rich_message=lambda *args, **kwargs: send_rich_message(*args, **kwargs),
    stage_invoices=lambda *args, **kwargs: imail_archive.stage_invoices(
        *args, **kwargs
    ),
    start_worker=lambda: imail_reminders.start_worker(),
)
_worker_lock = _bound._worker_lock
_claim_one = _bound._claim_one
_deliver = _bound._deliver
process_due_scheduled_mail = _bound.process_due_scheduled_mail
_worker_loop = _bound._worker_loop
start_scheduled_mail_worker = _bound.start_scheduled_mail_worker
