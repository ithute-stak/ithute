"""Compatibility exports for legacy iMail adapters."""

from ithute_imail.contacts import (
    PRESENCE_TTL_SECONDS,
    ContactHandlers,
    ContactStore,
    ExternalContact,
    WebmailBusinessChat,
    WebmailBusinessNote,
    WebmailBusinessPin,
    WebmailBusinessTask,
    WebmailContact,
    register_external_contacts,
    register_hosted_contacts,
)

__all__ = [
    "PRESENCE_TTL_SECONDS",
    "ContactHandlers",
    "ContactStore",
    "ExternalContact",
    "WebmailBusinessChat",
    "WebmailBusinessNote",
    "WebmailBusinessPin",
    "WebmailBusinessTask",
    "WebmailContact",
    "register_external_contacts",
    "register_hosted_contacts",
]
