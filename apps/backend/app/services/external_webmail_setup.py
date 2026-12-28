from app.services.mail_auth import discovery as discovery_auth
import imaplib as imaplib
import smtplib as smtplib


from app.core.config import settings
from app.core.security import encrypt_secret, hash_token
from app.services.external_webmail import (
    ExternalMailboxConfig,
    _assert_public_host,
    _redis,
    _session_key,
    _tls_context,
    normalized_config,
)
from app.services.mail_provider_detection import (
    mail_exchange_hosts,
    provider_candidates,
)


ExternalConnectionResult = discovery_auth.ExternalConnectionResult


ExternalSetupError = discovery_auth.ExternalSetupError


_SavedServerUnavailable = discovery_auth._SavedServerUnavailable


def _auth_service():
    return discovery_auth.ExternalSetup(
        assert_public_host=_assert_public_host,
        call_known_config=_known_config,
        call_persist_verified_session=_persist_verified_session,
        call_probe_imap=_probe_imap,
        call_probe_smtp=_probe_smtp,
        redis=_redis,
        session_key=_session_key,
        tls_context=_tls_context,
        call_connect_known_external_account=connect_known_external_account,
        encrypt_secret=encrypt_secret,
        hash_token=hash_token,
        mail_exchange_hosts=mail_exchange_hosts,
        normalized_config=normalized_config,
        provider_candidates=provider_candidates,
        settings=settings,
    )


def _probe_timeout() -> float:
    return _auth_service()._probe_timeout()


def _profile_key(address: str) -> str:
    return _auth_service()._profile_key(address)


def _persist_verified_session(config: ExternalMailboxConfig) -> str:
    """Create a session and remember only the verified connection profile.

    The password is encrypted in the short-lived session exactly as before, but
    it is never stored in the long-lived known-account profile.
    """
    return _auth_service()._persist_verified_session(config)


def _known_config(
    address: str, password: str, display_name: str
) -> ExternalMailboxConfig | None:
    """Load a previously verified external account without storing its password."""
    return _auth_service()._known_config(address, password, display_name)


def connect_known_external_account(
    *,
    address: str,
    password: str,
    display_name: str = "",
) -> ExternalConnectionResult | None:
    """Fast sign-in for an external mailbox that has already been verified."""
    return _auth_service().connect_known_external_account(
        address=address, password=password, display_name=display_name
    )


def _unique(rows):
    return _auth_service()._unique(rows)


def _incoming_candidates(address: str, host: str, port: int, security: str):
    return _auth_service()._incoming_candidates(address, host, port, security)


def _outgoing_candidates(address: str, host: str, port: int, security: str):
    return _auth_service()._outgoing_candidates(address, host, port, security)


def _probe_imap(
    host: str, port: int, security: str, username: str, password: str
) -> str:
    return _auth_service()._probe_imap(host, port, security, username, password)


def _probe_smtp(
    host: str, port: int, security: str, username: str, password: str
) -> str:
    return _auth_service()._probe_smtp(host, port, security, username, password)


def connect_external_account(
    *,
    address: str,
    username: str,
    password: str,
    display_name: str,
    imap_host: str = "",
    imap_port: int = 993,
    imap_security: str = "ssl",
    smtp_host: str = "",
    smtp_port: int = 587,
    smtp_security: str = "starttls",
    manual: bool = False,
) -> ExternalConnectionResult:
    return _auth_service().connect_external_account(
        address=address,
        username=username,
        password=password,
        display_name=display_name,
        imap_host=imap_host,
        imap_port=imap_port,
        imap_security=imap_security,
        smtp_host=smtp_host,
        smtp_port=smtp_port,
        smtp_security=smtp_security,
        manual=manual,
    )
