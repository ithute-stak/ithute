"""Ithute bindings and compatibility exports for iMail."""

from datetime import datetime as datetime
from datetime import timezone as timezone
from uuid import UUID as UUID

from fastapi import HTTPException as HTTPException
from sqlalchemy import select as select
from sqlalchemy.orm import Session as Session

from app.core.config import settings
from app.db.session import SessionLocal, get_db
from app.models import ConnectedMailAccount, Mailbox, MailboxStatus, MailMigrationJob
from app.services.connected_mail import ConnectedMailError, config_for_account
from app.services.mail_migration import migrate_imap_mailbox
from app.services.mail_workflows import bind_migration_connected as _bind_connected
from app.services.webmail import WebmailError, session_credentials

_bound = _bind_connected(
    ConnectedMailAccount=ConnectedMailAccount,
    ConnectedMailError=ConnectedMailError,
    MailMigrationJob=MailMigrationJob,
    Mailbox=Mailbox,
    MailboxStatus=MailboxStatus,
    SessionLocal=lambda *args, **kwargs: SessionLocal(*args, **kwargs),
    WebmailError=WebmailError,
    config_for_account=lambda *args, **kwargs: config_for_account(*args, **kwargs),
    get_db=get_db,
    migrate_imap_mailbox=migrate_imap_mailbox,
    session_credentials=session_credentials,
    settings=settings,
    call_owner=lambda *args, **kwargs: _owner(*args, **kwargs),
    call_account=lambda *args, **kwargs: _account(*args, **kwargs),
)
router = _bound.router
HOSTED_COOKIE = _bound.HOSTED_COOKIE
MigrationPhase = _bound.MigrationPhase
_owner = _bound._owner
_account = _bound._account
_status_parts = _bound._status_parts
_payload = _bound._payload
_run = _bound._run
_running_job = _bound._running_job
_new_job = _bound._new_job
list_jobs = _bound.list_jobs
get_job = _bound.get_job
start_connected = _bound.start_connected
resume = _bound.resume
