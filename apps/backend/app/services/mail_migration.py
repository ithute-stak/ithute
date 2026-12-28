"""Ithute bindings and compatibility exports for iMail."""

import imaplib as imaplib
import os as os
import re as re
import shutil as shutil
import ssl as ssl

from sqlalchemy import select as select

from app.core.config import settings
from app.db.session import SessionLocal
from app.models import Mailbox
from app.services.external_webmail import _assert_public_host, _tls_context
from app.services.mail_workflows import bind_migration_transfer as _bind_transfer

_bound = _bind_transfer(
    Mailbox=Mailbox,
    SessionLocal=lambda *args, **kwargs: SessionLocal(*args, **kwargs),
    _assert_public_host=lambda *args, **kwargs: _assert_public_host(*args, **kwargs),
    _tls_context=_tls_context,
    settings=settings,
)
_PROVIDER_DEFAULTS = _bound._PROVIDER_DEFAULTS
provider_endpoint = _bound.provider_endpoint
_xoauth2 = _bound._xoauth2
_folder_pair = _bound._folder_pair
_maildir_for = _bound._maildir_for
_maildir_root = _bound._maildir_root
_maildir_size = _bound._maildir_size
_configured_quota = _bound._configured_quota
_maildir_flags = _bound._maildir_flags
_internaldate_timestamp = _bound._internaldate_timestamp
_ensure_maildir = _bound._ensure_maildir
_already_imported = _bound._already_imported
_write_maildir_message = _bound._write_maildir_message
_quote_folder = _bound._quote_folder
_ensure_capacity = _bound._ensure_capacity
_open_source_client = _bound._open_source_client
migrate_imap_mailbox = _bound.migrate_imap_mailbox
