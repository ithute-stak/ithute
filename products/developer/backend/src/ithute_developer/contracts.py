"""Compatibility API for the application composition root."""

from .registry import (
    registry_list_secret_references,
    registry_create_secret_reference,
    registry_developer_clients,
    registry_create_developer_client,
    registry_create_webhook,
)
from .access import request_history, request_access, review_queue, review_decision
from .keys import key_fields, owned_keys, issue_key, revoke_key, live_key

__all__ = [
    "issue_key",
    "key_fields",
    "live_key",
    "owned_keys",
    "registry_create_developer_client",
    "registry_create_secret_reference",
    "registry_create_webhook",
    "registry_developer_clients",
    "registry_list_secret_references",
    "request_access",
    "request_history",
    "review_decision",
    "review_queue",
    "revoke_key",
]
