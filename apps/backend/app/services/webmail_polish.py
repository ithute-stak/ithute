from app.services.mail_inbox import sync
from app.services.mail_compose import hosted, markup
import logging
import smtplib as smtplib

import redis

from app.services.mail_contacts import (
    ContactStore,
    PRESENCE_TTL_SECONDS as PRESENCE_TTL_SECONDS,
)
from app.core.config import settings
from app.services.webmail import (
    WebmailError,
    _append_sent,
    _ensure_folder,
    _imap,
    _tls_context,
    sender_header,
)

logger = logging.getLogger(__name__)

ALLOWED_TAGS = markup.ALLOWED_TAGS
ALLOWED_ATTRS = markup.ALLOWED_ATTRS
SIGNATURE_ALLOWED_TAGS = markup.SIGNATURE_ALLOWED_TAGS
IMAGE_DATA_RE = markup.IMAGE_DATA_RE
IMAGE_SRC_RE = markup.IMAGE_SRC_RE
MAX_ATTACHMENT_BYTES = markup.MAX_ATTACHMENT_BYTES


def _redis():
    return redis.Redis.from_url(settings.redis_url, decode_responses=True)


ComposeStyles = markup.ComposeStyles
_picture_size = markup._picture_size
sanitize_html = markup.sanitize_html
_valid_image_data_url = markup._valid_image_data_url
_signature_attr_filter = markup._signature_attr_filter
sanitize_signature_html = markup.sanitize_signature_html

_signatures = hosted.SignatureStore(lambda: _redis())
signature = _signatures.signature
save_signature = _signatures.save_signature


# Preserve service imports and the host's Redis and error policies.
contact_store = ContactStore(lambda: _redis(), WebmailError)
_learn_contact = contact_store._learn_contact
learn_contacts_from_headers = contact_store.learn_contacts_from_headers
touch_presence = contact_store.touch_presence
contact_presence = contact_store.contact_presence
relationship_changes = contact_store.relationship_changes
set_contact_pinned = contact_store.set_contact_pinned
shared_contacts = contact_store.shared_contacts
add_relationship_note = contact_store.add_relationship_note
relationship_notes = contact_store.relationship_notes
add_relationship_task = contact_store.add_relationship_task
relationship_tasks = contact_store.relationship_tasks
internal_chat_messages = contact_store.internal_chat_messages
send_internal_chat = contact_store.send_internal_chat
contacts = contact_store.contacts
save_contact = contact_store.save_contact
_scan_contact_folder = contact_store._scan_contact_folder


mailbox_totals = sync.mailbox_totals
folder_counts = sync.FolderCounts(
    imap=lambda *args: _imap(*args),
    scan_contact_folder=lambda *args: _scan_contact_folder(*args),
    totals=lambda client: mailbox_totals(client),
).folder_counts


_embedded_signature_images = markup._embedded_signature_images
add_picture_body = markup.add_picture_body
_attachment_payloads = markup._attachment_payloads
_plain_signature = markup._plain_signature

send_rich_message = hosted.RichSender(
    timeout=lambda: settings.webmail_transport_timeout_seconds,
    smtp_endpoint=lambda: (settings.webmail_smtp_host, settings.webmail_smtp_port),
    sender_header=lambda *args, **kw: sender_header(*args, **kw),
    tls_context=lambda *args, **kw: _tls_context(*args, **kw),
    imap=lambda *args, **kw: _imap(*args, **kw),
    ensure_folder=lambda *args, **kw: _ensure_folder(*args, **kw),
    append_sent=lambda *args, **kw: _append_sent(*args, **kw),
    signature=lambda *args, **kw: signature(*args, **kw),
    learn_contacts_from_headers=lambda *args, **kw: learn_contacts_from_headers(
        *args, **kw
    ),
).send_rich_message
