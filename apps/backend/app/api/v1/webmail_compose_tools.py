"""Ithute bindings and compatibility exports for iMail."""

import json as json
from datetime import datetime as datetime
from datetime import timezone as timezone

from fastapi import HTTPException as HTTPException

from app.core.config import settings
from app.core.security import hash_token
from app.services.mail_workflows import bind_productivity_followups as _bind_followups
from app.services.webmail import WebmailError, _redis, session_credentials

_bound = _bind_followups(
    WebmailError=WebmailError,
    _redis=lambda *args, **kwargs: _redis(*args, **kwargs),
    hash_token=hash_token,
    session_credentials=session_credentials,
    settings=settings,
)
router = _bound.router
HOSTED_COOKIE = _bound.HOSTED_COOKIE
ComposeTemplateIn = _bound.ComposeTemplateIn
ComposeSignatureIn = _bound.ComposeSignatureIn
FollowUpIn = _bound.FollowUpIn
_mailbox_key = _bound._mailbox_key
_hash_key = _bound._hash_key
_decode_rows = _bound._decode_rows
_put = _bound._put
_remove = _bound._remove
list_templates = _bound.list_templates
create_template = _bound.create_template
update_template = _bound.update_template
delete_template = _bound.delete_template
list_signatures = _bound.list_signatures
create_signature = _bound.create_signature
update_signature = _bound.update_signature
delete_signature = _bound.delete_signature
list_follow_ups = _bound.list_follow_ups
create_follow_up = _bound.create_follow_up
complete_follow_up = _bound.complete_follow_up
delete_follow_up = _bound.delete_follow_up
