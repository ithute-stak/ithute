"""Ithute bindings and compatibility exports for iMail."""

from datetime import datetime as datetime
from datetime import timezone as timezone
from uuid import UUID as UUID

from fastapi import HTTPException as HTTPException
from fastapi import Request as Request
from sqlalchemy import select as select
from sqlalchemy.exc import IntegrityError as IntegrityError
from sqlalchemy.orm import Session as Session

from app.api.v1.external_webmail import EXTERNAL_COOKIE
from app.core.config import settings
from app.core.security import encrypt_secret
from app.db.session import get_db
from app.models import ConnectedMailAccount, Mailbox, MailboxStatus, MailSnooze
from app.services.connected_mail import (
    ConnectedMailError,
    config_for_account,
)
from app.services.connected_mail import attachment as connected_attachment
from app.services.connected_mail import delete_message as connected_delete
from app.services.connected_mail import folder_counts as connected_counts
from app.services.connected_mail import folders as connected_folders
from app.services.connected_mail import message as connected_message
from app.services.connected_mail import messages as connected_messages
from app.services.connected_mail import move_message as connected_move
from app.services.connected_mail import save_draft as connected_save_draft
from app.services.connected_mail import send_message as connected_send
from app.services.connected_mail import set_flags as connected_set_flags
from app.services.connected_mail import test_account as connected_test
from app.services.external_webmail import ExternalWebmailError as ExternalWebmailError
from app.services.external_webmail import session_config as external_session_config
from app.services.mail_oauth import (
    MailOAuthError,
    begin_oauth,
    consume_state,
    exchange_code,
    provider_capabilities,
)
from app.services.mail_provider_detection import (
    migration_provider_key,
    provider_detection_payload,
)
from app.services.mail_threads import annotate_thread
from app.services.mail_workflows import bind_accounts_routes as _bind_routes
from app.services.webmail import WebmailError as WebmailError
from app.services.webmail import messages as hosted_messages
from app.services.webmail import session_credentials

_bound = _bind_routes(
    ConnectedMailAccount=ConnectedMailAccount,
    ConnectedMailError=ConnectedMailError,
    EXTERNAL_COOKIE=EXTERNAL_COOKIE,
    MailOAuthError=MailOAuthError,
    MailSnooze=MailSnooze,
    Mailbox=Mailbox,
    MailboxStatus=MailboxStatus,
    annotate_thread=annotate_thread,
    begin_oauth=begin_oauth,
    config_for_account=lambda *args, **kwargs: config_for_account(*args, **kwargs),
    connected_attachment=connected_attachment,
    connected_counts=connected_counts,
    connected_delete=connected_delete,
    connected_folders=connected_folders,
    connected_message=connected_message,
    connected_messages=connected_messages,
    connected_move=connected_move,
    connected_save_draft=connected_save_draft,
    connected_send=connected_send,
    connected_set_flags=connected_set_flags,
    connected_test=connected_test,
    consume_state=consume_state,
    encrypt_secret=encrypt_secret,
    exchange_code=exchange_code,
    external_session_config=external_session_config,
    get_db=get_db,
    hosted_messages=hosted_messages,
    migration_provider_key=migration_provider_key,
    provider_capabilities=provider_capabilities,
    provider_detection_payload=provider_detection_payload,
    session_credentials=session_credentials,
    settings=settings,
    call_hosted_identity=lambda *args, **kwargs: _hosted_identity(*args, **kwargs),
    call_account=lambda *args, **kwargs: _account(*args, **kwargs),
)
router = _bound.router
HOSTED_COOKIE = _bound.HOSTED_COOKIE
RememberExternal = _bound.RememberExternal
AccountUpdate = _bound.AccountUpdate
MessageFlags = _bound.MessageFlags
MessageMove = _bound.MessageMove
ConnectedAttachmentIn = _bound.ConnectedAttachmentIn
ConnectedSendIn = _bound.ConnectedSendIn
ConnectedDraftIn = _bound.ConnectedDraftIn
SnoozeIn = _bound.SnoozeIn
_auth_service = _bound._auth_service
_hosted_identity = _bound._hosted_identity
_account = _bound._account
_account_payload = _bound._account_payload
_failure = _bound._failure
connected_capabilities = _bound.connected_capabilities
list_connected_accounts = _bound.list_connected_accounts
remember_external_session = _bound.remember_external_session
update_connected_account = _bound.update_connected_account
remove_connected_account = _bound.remove_connected_account
verify_connected_account = _bound.verify_connected_account
start_connected_oauth = _bound.start_connected_oauth
connected_oauth_callback = _bound.connected_oauth_callback
provider_config_key = _bound.provider_config_key
account_folders = _bound.account_folders
account_folder_counts = _bound.account_folder_counts
account_messages = _bound.account_messages
account_message = _bound.account_message
account_message_flags = _bound.account_message_flags
account_message_move = _bound.account_message_move
account_message_delete = _bound.account_message_delete
account_attachment = _bound.account_attachment
account_send = _bound.account_send
account_draft = _bound.account_draft
unified_inbox = _bound.unified_inbox
snooze_message = _bound.snooze_message
list_snoozes = _bound.list_snoozes
unsnooze = _bound.unsnooze
