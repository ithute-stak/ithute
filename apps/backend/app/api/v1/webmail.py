
"""Ithute bindings and compatibility exports for iMail."""
import re as re
from datetime import datetime as datetime
from datetime import timezone as timezone

import httpx as httpx
from fastapi import HTTPException as HTTPException
from fastapi import Request as Request
from fastapi import Response as Response
from sqlalchemy import select as select
from sqlalchemy.orm import Session as Session

from app.core.config import settings
from app.db.session import get_db
from app.models import (
    MailNode,
    MailRelationship,
    MailThreatModelVersion,
    MailThreatShadowPrediction,
    PhishingFinding,
    TrustedSenderProfile,
)
from app.models.mail import Mailbox, MailboxStatus, MailboxStorageType
from app.services import (
    imail_accounting,
    imail_archive,
    imail_ipay,
    imail_payroll_report,
    imail_push,
    imail_reminders,
    imail_reports,
    ithute_docs,
)
from app.services import webmail_account_registry as account_registry
from app.services.mail_appearance import SidebarChange as SidebarChange
from app.services.mail_appearance import ThemeChange as ThemeChange
from app.services.mail_appearance import appearance, sidebar
from app.services.mail_contacts import WebmailBusinessChat as WebmailBusinessChat
from app.services.mail_contacts import WebmailBusinessNote as WebmailBusinessNote
from app.services.mail_contacts import WebmailBusinessPin as WebmailBusinessPin
from app.services.mail_contacts import WebmailBusinessTask as WebmailBusinessTask
from app.services.mail_contacts import WebmailContact as WebmailContact
from app.services.mail_drafts import DraftSelection as DraftSelection
from app.services.mail_drafts import WebmailDraftVersion as WebmailDraftVersion
from app.services.mail_first_contact import (
    decorate_first_contact_html,
    decorate_first_contact_text,
    prepare_first_contact,
    record_successful_send,
)
from app.services.mail_intelligence import analyze_mail_message
from app.services.mail_intelligence_learning import feature_snapshot, training_readiness
from app.services.mail_reputation import observe_reputation, record_verified_verdict
from app.services.mail_sender_behavior import observe_sender_behavior
from app.services.mail_threat_canary import (
    automatic_rollback,
    baseline_floor,
    deterministic_canary_member,
    serving_source,
)
from app.services.mail_threat_model import predict
from app.services.mail_threat_shadow import baseline_probabilities
from app.services.mail_workflows import bind_business_routes as _bind_routes
from app.services.mail_workflows import bind_hosted_intelligence as _bind_intelligence
from app.services.mail_workflows import bind_hosted_messages as _bind_messages
from app.services.mail_workflows import bind_hosted_reputation as _bind_reputation
from app.services.mail_workflows import bind_hosted_session as _bind_session
from app.services.mailboxes import normalize_destination
from app.services.security_audit import record_webmail_security_event
from app.services.security_controls import (
    SecurityControlUnavailable,
    clear_webmail_login_failures,
    record_webmail_login_failure,
    webmail_login_allowed,
)
from app.services.webmail import (
    WebmailError,
    attachment,
    conversation_messages,
    create_session,
    delete_message,
    delete_session,
    display_name,
    folders,
    message,
    messages,
    messages_with_bodies,
    move_message,
    restore_draft,
    retire_sent_draft,
    save_display_name,
    save_draft,
    send_message,
    session_credentials,
    set_flags,
)
from app.services.webmail_polish import (
    contact_store,
    contacts,
    folder_counts,
    sanitize_html,
    save_signature,
    send_rich_message,
    shared_contacts,
    signature,
)

_bound = _bind_session(
    MailNode=MailNode,
    Mailbox=Mailbox,
    MailboxStatus=MailboxStatus,
    MailboxStorageType=MailboxStorageType,
    SecurityControlUnavailable=SecurityControlUnavailable,
    WebmailError=WebmailError,
    account_registry=account_registry,
    clear_webmail_login_failures=clear_webmail_login_failures,
    contact_store=contact_store,
    create_session=create_session,
    delete_session=delete_session,
    folders=lambda *args, **kwargs: folders(*args, **kwargs),
    get_db=get_db,
    imail_push=imail_push,
    messages=lambda *args, **kwargs: messages(*args, **kwargs),
    normalize_destination=normalize_destination,
    record_webmail_login_failure=record_webmail_login_failure,
    record_webmail_security_event=record_webmail_security_event,
    session_credentials=session_credentials,
    settings=settings,
    webmail_login_allowed=webmail_login_allowed,
    call_scoped_credentials=lambda *args, **kwargs: _scoped_credentials(
        *args, **kwargs
    ),
    call_authenticate_mailbox=lambda *args, **kwargs: _authenticate_mailbox(
        *args, **kwargs
    ),
)
contact_handlers = _bound.contact_handlers
router = _bound.router
UID_RE = _bound.UID_RE
CONTROL_CHARS_RE = _bound.CONTROL_CHARS_RE
_normalize_webmail_address = _bound._normalize_webmail_address
WebmailAddress = _bound.WebmailAddress
WebmailLogin = _bound.WebmailLogin
WebmailAttachment = _bound.WebmailAttachment
WebmailSend = _bound.WebmailSend
WebmailRichSend = _bound.WebmailRichSend
WebmailDraft = _bound.WebmailDraft
WebmailFlags = _bound.WebmailFlags
WebmailMove = _bound.WebmailMove
WebmailSignature = _bound.WebmailSignature
WebmailIdentity = _bound.WebmailIdentity
MailIntelligenceVerdict = _bound.MailIntelligenceVerdict
_failure = _bound._failure
_auth_service = _bound._auth_service
_credentials = _bound._credentials
_scoped_credentials = _bound._scoped_credentials
_uid = _bound._uid
_client_ip = _bound._client_ip
_security_event = _bound._security_event
_safe_attachment_name = _bound._safe_attachment_name
_mailbox_transport = _bound._mailbox_transport
_authenticate_mailbox = _bound._authenticate_mailbox
login = _bound.login
ACCOUNT_COOKIE = _bound.ACCOUNT_COOKIE
_account_request_guard = _bound._account_request_guard
_add_account = _bound._add_account
_list_accounts = _bound._list_accounts
_remove_account = _bound._remove_account
_remove_all_accounts = _bound._remove_all_accounts
session = _bound.session
logout = _bound.logout
BrowserPush = _bound.BrowserPush
browser_push = _bound.browser_push

_bound = _bind_reputation(
    MailThreatModelVersion=MailThreatModelVersion,
    MailThreatShadowPrediction=MailThreatShadowPrediction,
    Mailbox=Mailbox,
    MailboxStatus=MailboxStatus,
    TrustedSenderProfile=TrustedSenderProfile,
    analyze_mail_message=analyze_mail_message,
    automatic_rollback=automatic_rollback,
    baseline_floor=baseline_floor,
    baseline_probabilities=baseline_probabilities,
    deterministic_canary_member=deterministic_canary_member,
    feature_snapshot=feature_snapshot,
    observe_reputation=observe_reputation,
    predict=predict,
    serving_source=serving_source,
)
_trusted_sender_registry = _bound._trusted_sender_registry
_analyze_with_reputation = _bound._analyze_with_reputation
_resolve_shadow_predictions = _bound._resolve_shadow_predictions
_automatic_rollback_models = _bound._automatic_rollback_models
_prediction_for_model = _bound._prediction_for_model
_shadow_score_message = _bound._shadow_score_message
_bound = _bind_intelligence(
    MailIntelligenceVerdict=MailIntelligenceVerdict,
    Mailbox=Mailbox,
    MailboxStatus=MailboxStatus,
    PhishingFinding=PhishingFinding,
    WebmailError=WebmailError,
    _analyze_with_reputation=_analyze_with_reputation,
    _automatic_rollback_models=_automatic_rollback_models,
    _failure=_failure,
    _resolve_shadow_predictions=_resolve_shadow_predictions,
    _scoped_credentials=lambda *args, **kwargs: _scoped_credentials(*args, **kwargs),
    _shadow_score_message=_shadow_score_message,
    _trusted_sender_registry=_trusted_sender_registry,
    _uid=_uid,
    conversation_messages=conversation_messages,
    feature_snapshot=feature_snapshot,
    folder_counts=folder_counts,
    folders=lambda *args, **kwargs: folders(*args, **kwargs),
    get_db=get_db,
    message=message,
    messages=lambda *args, **kwargs: messages(*args, **kwargs),
    messages_with_bodies=messages_with_bodies,
    observe_sender_behavior=observe_sender_behavior,
    record_verified_verdict=record_verified_verdict,
    router=router,
    settings=settings,
    training_readiness=training_readiness,
)
list_folders = _bound.list_folders
counts = _bound.counts
list_messages = _bound.list_messages
related_messages = _bound.related_messages
get_message = _bound.get_message
get_message_intelligence = _bound.get_message_intelligence
analyze_message_batch = _bound.analyze_message_batch
save_message_intelligence_verdict = _bound.save_message_intelligence_verdict
mail_intelligence_training_status = _bound.mail_intelligence_training_status

_bound = _bind_messages(
    MailRelationship=MailRelationship,
    Mailbox=Mailbox,
    WebmailAddress=WebmailAddress,
    WebmailDraft=WebmailDraft,
    WebmailError=WebmailError,
    WebmailRichSend=WebmailRichSend,
    WebmailSend=WebmailSend,
    _failure=_failure,
    _safe_attachment_name=_safe_attachment_name,
    _scoped_credentials=lambda *args, **kwargs: _scoped_credentials(*args, **kwargs),
    _uid=_uid,
    appearance=appearance,
    attachment=lambda *args, **kwargs: attachment(*args, **kwargs),
    contact_handlers=contact_handlers,
    contacts=lambda *args, **kwargs: contacts(*args, **kwargs),
    decorate_first_contact_html=lambda *args, **kwargs: decorate_first_contact_html(
        *args, **kwargs
    ),
    decorate_first_contact_text=lambda *args, **kwargs: decorate_first_contact_text(
        *args, **kwargs
    ),
    delete_message=lambda *args, **kwargs: delete_message(*args, **kwargs),
    display_name=display_name,
    get_db=get_db,
    imail_archive=imail_archive,
    move_message=lambda *args, **kwargs: move_message(*args, **kwargs),
    prepare_first_contact=lambda *args, **kwargs: prepare_first_contact(
        *args, **kwargs
    ),
    record_successful_send=lambda *args, **kwargs: record_successful_send(
        *args, **kwargs
    ),
    restore_draft=restore_draft,
    retire_sent_draft=lambda *args, **kwargs: retire_sent_draft(*args, **kwargs),
    router=router,
    sanitize_html=sanitize_html,
    save_display_name=save_display_name,
    save_draft=save_draft,
    save_signature=save_signature,
    send_message=lambda *args, **kwargs: send_message(*args, **kwargs),
    send_rich_message=lambda *args, **kwargs: send_rich_message(*args, **kwargs),
    set_flags=lambda *args, **kwargs: set_flags(*args, **kwargs),
    settings=settings,
    shared_contacts=lambda *args, **kwargs: shared_contacts(*args, **kwargs),
    sidebar=sidebar,
    signature=lambda *args, **kwargs: signature(*args, **kwargs),
    call_business_conversation_rows=lambda *args, **kwargs: _business_conversation_rows(
        *args, **kwargs
    ),
)
update_flags = _bound.update_flags
move = _bound.move
remove = _bound.remove
download_attachment = _bound.download_attachment
reopen_draft = _bound.reopen_draft
draft = _bound.draft
get_appearance = _bound.get_appearance
put_appearance = _bound.put_appearance
get_sidebar = _bound.get_sidebar
put_sidebar = _bound.put_sidebar
get_identity = _bound.get_identity
put_identity = _bound.put_identity
get_signature = _bound.get_signature
put_signature = _bound.put_signature
_business_conversation_rows = _bound._business_conversation_rows
_contact_routes = _bound._contact_routes
get_contacts = _bound.get_contacts
get_business_changes = _bound.get_business_changes
get_business_contacts = _bound.get_business_contacts
get_business_conversation = _bound.get_business_conversation
pin_business_contact = _bound.pin_business_contact
get_business_workspace = _bound.get_business_workspace
create_business_note = _bound.create_business_note
create_business_task = _bound.create_business_task
get_business_chat = _bound.get_business_chat
create_business_chat = _bound.create_business_chat
put_contact = _bound.put_contact
mail_relationships = _bound.mail_relationships
compose = _bound.compose
compose_rich = _bound.compose_rich

_bound = _bind_routes(
    _scoped_credentials=lambda *args, **kwargs: _scoped_credentials(*args, **kwargs),
    decorate_first_contact_html=lambda *args, **kwargs: decorate_first_contact_html(
        *args, **kwargs
    ),
    decorate_first_contact_text=lambda *args, **kwargs: decorate_first_contact_text(
        *args, **kwargs
    ),
    get_db=get_db,
    imail_accounting=imail_accounting,
    imail_archive=imail_archive,
    imail_ipay=imail_ipay,
    imail_payroll_report=imail_payroll_report,
    imail_reminders=imail_reminders,
    imail_reports=imail_reports,
    ithute_docs=ithute_docs,
    prepare_first_contact=lambda *args, **kwargs: prepare_first_contact(
        *args, **kwargs
    ),
    record_successful_send=lambda *args, **kwargs: record_successful_send(
        *args, **kwargs
    ),
    router=router,
    send_rich_message=lambda *args, **kwargs: send_rich_message(*args, **kwargs),
    settings=settings,
)
_business_service = _bound._business_service
draft_business_document = _bound.draft_business_document
render_business_document = _bound.render_business_document
_archive_owner = _bound._archive_owner
document_branding = _bound.document_branding
choose_document_branding = _bound.choose_document_branding
ArchiveFilters = _bound.ArchiveFilters
list_saved_documents = _bound.list_saved_documents
open_saved_document = _bound.open_saved_document
save_document = _bound.save_document
estimate_payslip = _bound.estimate_payslip
create_monthly_payslip = _bound.create_monthly_payslip
payroll_report = _bound.payroll_report
payroll_roster = _bound.payroll_roster
review_payroll = _bound.review_payroll
send_payroll = _bound.send_payroll
invoice_dashboard = _bound.invoice_dashboard
invoice_reminders = _bound.invoice_reminders
_deliver_receipt = _bound._deliver_receipt
record_invoice_payment = _bound.record_invoice_payment
download_payment_receipt = _bound.download_payment_receipt
retry_payment_receipt = _bound.retry_payment_receipt
reverse_invoice_payment = _bound.reverse_invoice_payment
repeat_invoice = _bound.repeat_invoice
business_report = _bound.business_report
invoice_credit_note = _bound.invoice_credit_note
document_activity = _bound.document_activity
document_reviews = _bound.document_reviews
request_document_review = _bound.request_document_review
preview_for_review = _bound.preview_for_review
document_review_decision = _bound.document_review_decision
invoice_checkout = _bound.invoice_checkout
invoice_checkout_document = _bound.invoice_checkout_document
accounts_report = _bound.accounts_report
accounts_entry = _bound.accounts_entry
order_pdf = _bound.order_pdf
