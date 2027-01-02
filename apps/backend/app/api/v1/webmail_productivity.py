"""Ithute bindings and compatibility exports for iMail."""

from datetime import datetime as datetime
from datetime import timedelta as timedelta
from datetime import timezone as timezone
from uuid import UUID as UUID

from fastapi import HTTPException as HTTPException
from sqlalchemy import select as select
from sqlalchemy.exc import IntegrityError as IntegrityError
from sqlalchemy.orm import Session as Session

from app.core.config import settings
from app.core.security import encrypt_secret, hash_token
from app.db.session import get_db
from app.models import (
    ConnectedMailAccount,
    Mailbox,
    MailboxRule,
    MailboxStatus,
    MailReadReceiptEvidence,
    ScheduledMail,
)
from app.services.connected_mail import (
    ConnectedMailError,
    config_for_account,
)
from app.services.connected_mail import messages as connected_messages
from app.services.connected_mail import move_message as connected_move
from app.services.connected_mail import set_flags as connected_flags
from app.services.mail_workflows import bind_productivity_routes as _bind_routes
from app.services.scheduled_mail import start_scheduled_mail_worker
from app.services.webmail import (
    WebmailError,
    session_credentials,
)
from app.services.webmail import _redis as webmail_redis
from app.services.webmail import messages as hosted_messages
from app.services.webmail import move_message as hosted_move
from app.services.webmail import set_flags as hosted_flags

_bound = _bind_routes(
    ConnectedMailAccount=ConnectedMailAccount,
    ConnectedMailError=ConnectedMailError,
    MailReadReceiptEvidence=MailReadReceiptEvidence,
    Mailbox=Mailbox,
    MailboxRule=MailboxRule,
    MailboxStatus=MailboxStatus,
    ScheduledMail=ScheduledMail,
    WebmailError=WebmailError,
    config_for_account=lambda *args, **kwargs: config_for_account(*args, **kwargs),
    connected_flags=connected_flags,
    connected_messages=connected_messages,
    connected_move=connected_move,
    encrypt_secret=encrypt_secret,
    get_db=get_db,
    hash_token=hash_token,
    hosted_flags=hosted_flags,
    hosted_messages=hosted_messages,
    hosted_move=hosted_move,
    session_credentials=session_credentials,
    settings=settings,
    start_scheduled_mail_worker=start_scheduled_mail_worker,
    webmail_redis=webmail_redis,
    call_owner=lambda *args, **kwargs: _owner(*args, **kwargs),
    call_scheduled_payload=lambda *args, **kwargs: _scheduled_payload(*args, **kwargs),
)
router = _bound.router
HOSTED_COOKIE = _bound.HOSTED_COOKIE
RULE_ACTIONS = _bound.RULE_ACTIONS
RuleIn = _bound.RuleIn
RulePatch = _bound.RulePatch
ScheduledAttachment = _bound.ScheduledAttachment
ScheduledDraftVersion = _bound.ScheduledDraftVersion
ScheduleIn = _bound.ScheduleIn
_owner = _bound._owner
_owned_account = _bound._owned_account
_validate_conditions = _bound._validate_conditions
_validate_actions = _bound._validate_actions
_rule_payload = _bound._rule_payload
_matches = _bound._matches
_processed_key = _bound._processed_key
_apply_actions_hosted = _bound._apply_actions_hosted
_apply_actions_connected = _bound._apply_actions_connected
list_rules = _bound.list_rules
create_rule = _bound.create_rule
update_rule = _bound.update_rule
delete_rule = _bound.delete_rule
run_rules = _bound.run_rules
_scheduled_payload = _bound._scheduled_payload
list_scheduled = _bound.list_scheduled
schedule_message = _bound.schedule_message
delivery_status = _bound.delivery_status
cancel_scheduled = _bound.cancel_scheduled
retry_scheduled = _bound.retry_scheduled
read_receipt_evidence = _bound.read_receipt_evidence
