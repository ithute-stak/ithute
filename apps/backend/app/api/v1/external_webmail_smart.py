"""Ithute bindings and compatibility exports for iMail."""

import json as json
from datetime import datetime as datetime
from datetime import timezone as timezone
from uuid import UUID as UUID

from fastapi import HTTPException as HTTPException
from fastapi import Request as Request
from fastapi import Response as Response
from sqlalchemy import select as select
from sqlalchemy.orm import Session as Session

from app.api.v1 import external_webmail as legacy_external
from app.core.config import settings
from app.db.session import SessionLocal, get_db
from app.models import AuditLog, Domain, Mailbox, MailboxStatus, MailMigrationJob
from app.services.external_webmail import (
    ExternalMailboxConfig,
    ExternalWebmailError,
    session_config,
)
from app.services.mail_migration import migrate_imap_mailbox
from app.services.mail_provider_detection import (
    detect_mail_provider,
    migration_provider_key,
    provider_detection_payload,
)
from app.services.mail_workflows import bind_external_automatic as _bind_automatic
from app.services.mail_workflows import bind_migration_external as _bind_external
from app.services.webmail import WebmailError as WebmailError
from app.services.webmail import session_credentials

_bound = _bind_automatic(
    Domain=Domain,
    Mailbox=Mailbox,
    get_db=get_db,
    legacy_external=legacy_external,
    provider_detection_payload=provider_detection_payload,
    settings=settings,
)
router = _bound.router
EXTERNAL_COOKIE = _bound.EXTERNAL_COOKIE
HOSTED_COOKIE = _bound.HOSTED_COOKIE
MigrationPhase = _bound.MigrationPhase
WebmailMigrationStart = _bound.WebmailMigrationStart
_auth_service = _bound._auth_service
_looks_generated = _bound._looks_generated
_provider_adjusted_login = _bound._provider_adjusted_login
provider_detect = _bound.provider_detect
automatic_login = _bound.automatic_login
smart_login = _bound.smart_login

_bound = _bind_external(
    AuditLog=AuditLog,
    EXTERNAL_COOKIE=EXTERNAL_COOKIE,
    ExternalMailboxConfig=ExternalMailboxConfig,
    ExternalWebmailError=ExternalWebmailError,
    HOSTED_COOKIE=HOSTED_COOKIE,
    MailMigrationJob=MailMigrationJob,
    Mailbox=Mailbox,
    MailboxStatus=MailboxStatus,
    MigrationPhase=MigrationPhase,
    SessionLocal=lambda *args, **kwargs: SessionLocal(*args, **kwargs),
    WebmailError=WebmailError,
    WebmailMigrationStart=WebmailMigrationStart,
    detect_mail_provider=detect_mail_provider,
    get_db=get_db,
    migrate_imap_mailbox=migrate_imap_mailbox,
    migration_provider_key=migration_provider_key,
    router=router,
    session_config=lambda *args, **kwargs: session_config(*args, **kwargs),
    session_credentials=session_credentials,
)
_source_config = _bound._source_config
_hosted_address = _bound._hosted_address
_active_mailbox = _bound._active_mailbox
_status_parts = _bound._status_parts
_job_payload = _bound._job_payload
migration_readiness = _bound.migration_readiness
_run_migration_job = _bound._run_migration_job
_running_job = _bound._running_job
_prior_sync = _bound._prior_sync
start_migration = _bound.start_migration
resume_migration = _bound.resume_migration
migration_jobs = _bound.migration_jobs
migration_job = _bound.migration_job
