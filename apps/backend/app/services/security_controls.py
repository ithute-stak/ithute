from app.services.mail_auth import limits as limits_auth

import redis

from app.core.config import settings


SecurityControlUnavailable = limits_auth.SecurityControlUnavailable


def _redis():
    return redis.Redis.from_url(settings.redis_url, decode_responses=True)


def _auth_service():
    return limits_auth.LoginLimits(
        redis=_redis,
        settings=settings,
    )


def _identity(address: str, client_ip: str) -> str:
    return _auth_service()._identity(address, client_ip)


def _attempt_key(address: str, client_ip: str) -> str:
    return _auth_service()._attempt_key(address, client_ip)


def _lock_key(address: str, client_ip: str) -> str:
    return _auth_service()._lock_key(address, client_ip)


def webmail_login_allowed(address: str, client_ip: str) -> tuple[bool, int]:
    """Return whether a mailbox login is allowed and remaining lock seconds.

    Keys contain only a SHA-256 digest of address+IP, so Redis does not retain
    plaintext mailbox identifiers as part of the abuse-control namespace.
    """
    return _auth_service().webmail_login_allowed(address, client_ip)


def record_webmail_login_failure(address: str, client_ip: str) -> tuple[int, bool]:
    return _auth_service().record_webmail_login_failure(address, client_ip)


def clear_webmail_login_failures(address: str, client_ip: str) -> None:
    return _auth_service().clear_webmail_login_failures(address, client_ip)
