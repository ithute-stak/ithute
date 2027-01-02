"""Direct OAuth exchanges for the independent Google and Microsoft adapters."""

import base64
import os
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any
from uuid import UUID

import httpx
import jwt

from ..auth.state import MailOAuthError


@lru_cache(maxsize=2)
def keys(provider):
    uri = (
        "https://www.googleapis.com/oauth2/v3/certs"
        if provider == "google"
        else "https://login.microsoftonline.com/common/discovery/v2.0/keys"
    )
    return jwt.PyJWKClient(uri, timeout=10)


def verify_identity(config, token, nonce):
    try:
        signing = keys(config.key).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing.key,
            algorithms=["RS256"],
            audience=config.client_id,
            options={"require": ["exp", "iat", "iss", "sub", "nonce"]},
        )
        if not nonce or not secrets.compare_digest(claims["nonce"], nonce):
            raise ValueError
        if config.key == "google":
            if (
                claims["iss"]
                not in ("accounts.google.com", "https://accounts.google.com")
                or claims.get("email_verified") is not True
            ):
                raise ValueError
        else:
            tenant = str(UUID(claims["tid"]))
            expected = _env("IMAIL_MICROSOFT_TENANT").lower() or "common"
            if expected not in ("common", "organizations", "consumers", tenant):
                raise ValueError
            consumer = tenant == "9188040d-6c67-4c5b-b112-36a304b66dad"
            if (expected == "organizations" and consumer) or (
                expected == "consumers" and not consumer
            ):
                raise ValueError
            if claims["iss"] != f"https://login.microsoftonline.com/{tenant}/v2.0":
                raise ValueError
        return claims
    except (jwt.PyJWTError, KeyError, ValueError, TypeError, OSError) as exc:
        raise MailOAuthError("Unable to verify provider identity") from exc


@dataclass(frozen=True)
class OAuthProviderConfig:
    key: str
    name: str
    client_id: str
    client_secret: str = field(repr=False)
    redirect_uri: str
    authorize_url: str
    token_url: str
    scopes: tuple[str, ...]
    imap_host: str
    smtp_host: str

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret and self.redirect_uri)


def _env(name: str) -> str:
    return (os.getenv(name) or "").strip()


def _google() -> OAuthProviderConfig:
    return OAuthProviderConfig(
        key="google",
        name="Google / Gmail",
        client_id=_env("IMAIL_GOOGLE_CLIENT_ID"),
        client_secret=_env("IMAIL_GOOGLE_CLIENT_SECRET"),
        redirect_uri=_env("IMAIL_GOOGLE_REDIRECT_URI"),
        authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",
        scopes=("openid", "email", "profile", "https://mail.google.com/"),
        imap_host="imap.gmail.com",
        smtp_host="smtp.gmail.com",
    )


def _microsoft() -> OAuthProviderConfig:
    tenant = _env("IMAIL_MICROSOFT_TENANT") or "common"
    base = f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0"
    return OAuthProviderConfig(
        key="microsoft",
        name="Microsoft 365 / Outlook",
        client_id=_env("IMAIL_MICROSOFT_CLIENT_ID"),
        client_secret=_env("IMAIL_MICROSOFT_CLIENT_SECRET"),
        redirect_uri=_env("IMAIL_MICROSOFT_REDIRECT_URI"),
        authorize_url=f"{base}/authorize",
        token_url=f"{base}/token",
        scopes=(
            "openid",
            "profile",
            "email",
            "offline_access",
            "https://outlook.office.com/IMAP.AccessAsUser.All",
            "https://outlook.office.com/SMTP.Send",
        ),
        imap_host="outlook.office365.com",
        smtp_host="smtp.office365.com",
    )


def provider_config(provider: str) -> OAuthProviderConfig:
    key = (provider or "").strip().lower()
    if key in {"google", "gmail", "google-workspace"}:
        return _google()
    if key in {"microsoft", "microsoft365", "office365", "outlook"}:
        return _microsoft()
    raise MailOAuthError("This mail provider does not support OAuth connection yet")


def provider_capabilities() -> list[dict[str, Any]]:
    rows = []
    for item in (_google(), _microsoft()):
        rows.append(
            {
                "provider": item.key,
                "name": item.name,
                "configured": item.configured,
                "imap_host": item.imap_host,
                "smtp_host": item.smtp_host,
            }
        )
    return rows


def exchange_code(provider: str, code: str, nonce: str) -> dict[str, Any]:
    config = provider_config(provider)
    if not config.configured:
        raise MailOAuthError(f"{config.name} OAuth is not configured")
    if not code:
        raise MailOAuthError("OAuth authorization code is missing")

    try:
        response = httpx.post(
            config.token_url,
            data={
                "client_id": config.client_id,
                "client_secret": config.client_secret,
                "code": code,
                "redirect_uri": config.redirect_uri,
                "grant_type": "authorization_code",
            },
            timeout=20.0,
        )
    except httpx.HTTPError as exc:
        raise MailOAuthError(f"Unable to contact {config.name} OAuth service") from exc
    if response.status_code >= 400:
        raise MailOAuthError(f"{config.name} rejected the authorization exchange")
    try:
        data = response.json()
    except ValueError as exc:
        raise MailOAuthError(
            f"{config.name} returned an invalid OAuth response"
        ) from exc

    access_token = str(data.get("access_token") or "")
    refresh_token = str(data.get("refresh_token") or "")
    if not access_token:
        raise MailOAuthError(f"{config.name} did not return an access token")
    expires_in = max(60, int(data.get("expires_in") or 3600))
    claims = verify_identity(config, str(data.get("id_token") or ""), nonce)
    address = (
        str(
            claims.get("email")
            or claims.get("preferred_username")
            or claims.get("upn")
            or ""
        )
        .strip()
        .lower()
    )

    if "@" not in address:
        raise MailOAuthError(f"{config.name} did not provide a usable mailbox address")

    return {
        "provider": config.key,
        "address": address,
        "display_name": str(claims.get("name") or "").strip()[:255],
        "access_token": access_token,
        "refresh_token": refresh_token,
        "expires_at": datetime.now(UTC) + timedelta(seconds=expires_in),
        "scope": str(data.get("scope") or " ".join(config.scopes)).split(),
        "imap_host": config.imap_host,
        "imap_port": 993,
        "imap_security": "ssl",
        "smtp_host": config.smtp_host,
        "smtp_port": 587,
        "smtp_security": "starttls",
    }


def refresh_access_token(provider: str, refresh_token: str) -> dict[str, Any]:
    config = provider_config(provider)
    if not config.configured or not refresh_token:
        raise MailOAuthError("OAuth refresh is not available for this account")
    data = {
        "client_id": config.client_id,
        "client_secret": config.client_secret,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }
    if config.key == "microsoft":
        data["scope"] = " ".join(config.scopes)
    try:
        response = httpx.post(
            config.token_url,
            data=data,
            timeout=20.0,
        )
    except httpx.HTTPError as exc:
        raise MailOAuthError(f"Unable to refresh {config.name} authorization") from exc
    if response.status_code >= 400:
        raise MailOAuthError(f"{config.name} authorization needs to be renewed")
    try:
        payload = response.json()
    except ValueError as exc:
        raise MailOAuthError(
            f"{config.name} returned an invalid refresh response"
        ) from exc
    access_token = str(payload.get("access_token") or "")
    if not access_token:
        raise MailOAuthError(f"{config.name} did not return a refreshed access token")
    expires_in = max(60, int(payload.get("expires_in") or 3600))
    return {
        "access_token": access_token,
        "refresh_token": str(payload.get("refresh_token") or refresh_token),
        "expires_at": datetime.now(UTC) + timedelta(seconds=expires_in),
        "scope": str(payload.get("scope") or "").split(),
    }


def xoauth2_bytes(username: str, access_token: str) -> bytes:
    return f"user={username}\x01auth=Bearer {access_token}\x01\x01".encode()


def xoauth2_smtp_value(username: str, access_token: str) -> str:
    return base64.b64encode(xoauth2_bytes(username, access_token)).decode("ascii")
