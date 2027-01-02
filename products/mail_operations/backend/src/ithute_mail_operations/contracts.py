"""Compatibility API for the application composition root."""

from .routing import MailRoutingSyncError, _safe_host, route_tables
from .authentication import (
    SELECTOR_RE,
    normalize_selector,
    recommended_records,
    MailDNSReconcileError,
    next_selector,
)
from .monitoring import node_ready, overall_status
from .addresses import (
    LOCAL_PART_RE,
    normalize_local_part,
    mailbox_address,
    normalize_destination,
    validate_mailbox_password,
    mailbox_home,
    utcnow,
)
from .reputation import sender_identity, _state, _confidence, _score
from .queue import QUEUE_ID_RE, _queue_id, DeliveryQueue
from .mailboxes import Mailboxes

__all__ = [
    "DeliveryQueue",
    "LOCAL_PART_RE",
    "MailDNSReconcileError",
    "MailRoutingSyncError",
    "Mailboxes",
    "QUEUE_ID_RE",
    "SELECTOR_RE",
    "_confidence",
    "_queue_id",
    "_safe_host",
    "_score",
    "_state",
    "mailbox_address",
    "mailbox_home",
    "next_selector",
    "node_ready",
    "normalize_destination",
    "normalize_local_part",
    "normalize_selector",
    "overall_status",
    "recommended_records",
    "route_tables",
    "sender_identity",
    "utcnow",
    "validate_mailbox_password",
]
