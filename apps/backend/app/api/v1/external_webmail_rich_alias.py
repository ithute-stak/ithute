"""Ithute bindings and compatibility exports for iMail."""

from app.api.v1.external_webmail import EXTERNAL_COOKIE
from app.api.v1.external_webmail_rich import (
    RichDraft,
    RichSend,
    save_rich_draft,
    send_rich,
)
from app.services.mail_workflows import bind_external_aliases as _bind_aliases

_bound = _bind_aliases(
    EXTERNAL_COOKIE=EXTERNAL_COOKIE,
    RichDraft=RichDraft,
    RichSend=RichSend,
    save_rich_draft=save_rich_draft,
    send_rich=send_rich,
)
router = _bound.router
send_alias = _bound.send_alias
draft_alias = _bound.draft_alias
