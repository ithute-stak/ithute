"""Compatibility bindings for the browser account registry."""

from app.services.mail_auth import registry as registry_auth


from app.core.security import hash_token
from app.services.webmail import (
    WebmailError as WebmailError,
    _redis,
    _session_key,
    session_credentials,
)

MAX_ACCOUNTS = registry_auth.MAX_ACCOUNTS
REGISTRY_TTL = registry_auth.REGISTRY_TTL
_ID = registry_auth._ID


def _auth_service():
    return registry_auth.AccountRegistry(
        redis=_redis,
        session_key=_session_key,
        hash_token=hash_token,
        session_credentials=session_credentials,
    )


def _key(registry: str) -> str:
    return _auth_service()._key(registry)


def create_registry() -> str:
    return _auth_service().create_registry()


# A registry owns newly created session tokens exclusively. Callers must not
# transfer a token from another registry or the legacy cookie.
_PRUNE = registry_auth._PRUNE

_ADD = registry_auth._ADD


def _owner_key(token: str) -> str:
    return _auth_service()._owner_key(token)


def register_authenticated_session(registry: str, session_token: str) -> str:
    return _auth_service().register_authenticated_session(registry, session_token)


def _entries(registry: str) -> dict:
    return _auth_service()._entries(registry)


def resolve_account(registry: str, account_id: str) -> tuple[str, str]:
    return _auth_service().resolve_account(registry, account_id)


def list_accounts(registry: str) -> list[dict]:
    return _auth_service().list_accounts(registry)


# Atomic removal checks ownership before deleting the underlying session.
_REVOKE = registry_auth._REVOKE


def revoke_account(registry: str, account_id: str) -> bool:
    return _auth_service().revoke_account(registry, account_id)


def revoke_registry(registry: str) -> int:
    return _auth_service().revoke_registry(registry)
