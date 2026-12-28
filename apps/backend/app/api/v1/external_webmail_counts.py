"""Ithute bindings and compatibility exports for iMail."""

from app.api.v1.external_webmail import EXTERNAL_COOKIE, _config, _failure
from app.services.external_webmail import (
    ExternalWebmailError,
    _imap,
    _list_folder_names,
)
from app.services.mail_workflows import bind_external_counts as _bind_counts

_bound = _bind_counts(
    EXTERNAL_COOKIE=EXTERNAL_COOKIE,
    ExternalWebmailError=ExternalWebmailError,
    _config=_config,
    _failure=_failure,
    _imap=lambda *args, **kwargs: _imap(*args, **kwargs),
    _list_folder_names=_list_folder_names,
)
router = _bound.router
_uid_count = _bound._uid_count
exact_folder_counts = _bound.exact_folder_counts
