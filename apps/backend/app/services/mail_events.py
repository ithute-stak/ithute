"""Connect the iMail event transport to host configuration and IMAP."""

from typing import Any

from app.core.config import settings
from app.services.mail_notifications import events
from app.services.webmail import _imap

redis = events.redis
async_redis = events.async_redis
STREAM_MAXLEN = events.STREAM_MAXLEN
POLL_SECONDS = events.POLL_SECONDS
_bounded_env_int = events._bounded_env_int
_mailbox_hash = events._mailbox_hash
stream_key = events.stream_key
fingerprint_key = events.fingerprint_key
probe_lock_key = events.probe_lock_key
_event_fields = events._event_fields


def _mailbox_counts(address: str, password: str):
    return events.mailbox_counts(_imap, address, password)


def publish_mail_event(
    address: str, event_type: str, data: dict[str, Any] | None = None
) -> str | None:
    return events.publish_mail_event(settings.redis_url, address, event_type, data)


class MailEventStream(events.MailEventStream):
    def __init__(self, address: str):
        super().__init__(address, redis_url=settings.redis_url, counts=_mailbox_counts)
