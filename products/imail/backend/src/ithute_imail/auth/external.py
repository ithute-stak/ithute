import ipaddress
import json
import re
import secrets
import socket
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

import redis

from ..inbox.providers import ExternalWebmailError

ALLOWED_IMAP_PORTS = {143, 993}


ALLOWED_SMTP_PORTS = {25, 465, 587, 2525}


ALLOWED_SECURITY = {"ssl", "starttls"}


MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024


HOST_RE = re.compile(r"^[A-Za-z0-9.-]{1,253}$")


@dataclass(frozen=True)
class ExternalMailboxConfig:
    address: str
    username: str
    password: str
    display_name: str
    imap_host: str
    imap_port: int
    imap_security: str
    smtp_host: str
    smtp_port: int
    smtp_security: str

    def public_dict(self) -> dict:
        return {
            "address": self.address,
            "username": self.username,
            "display_name": self.display_name,
            "imap_host": self.imap_host,
            "imap_port": self.imap_port,
            "imap_security": self.imap_security,
            "smtp_host": self.smtp_host,
            "smtp_port": self.smtp_port,
            "smtp_security": self.smtp_security,
        }


@dataclass(frozen=True)
class ExternalSessions:
    call_assert_public_host: Callable
    imap: Callable
    redis: Callable
    smtp: Callable
    decrypt_secret: Callable
    encrypt_secret: Callable
    hash_token: Callable
    settings: Any
    call_test_account: Callable

    def _session_key(self, token: str) -> str:
        return f"webmail:external-session:{self.hash_token(token)}"

    def _clean_host(self, value: str) -> str:
        host = (value or "").strip().rstrip(".").lower()
        if (
            not host
            or "://" in host
            or "/" in host
            or "@" in host
            or not HOST_RE.fullmatch(host)
        ):
            raise ExternalWebmailError("Enter a valid mail server hostname")
        return host

    def _assert_public_host(self, host: str, port: int) -> None:
        host = self._clean_host(host)
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise ExternalWebmailError(
                f"Mail server {host} could not be resolved"
            ) from exc
        if not infos:
            raise ExternalWebmailError(f"Mail server {host} could not be resolved")
        addresses = {row[4][0].split("%", 1)[0] for row in infos if row and row[4]}
        if not addresses:
            raise ExternalWebmailError(f"Mail server {host} could not be resolved")
        for raw in addresses:
            try:
                address = ipaddress.ip_address(raw)
            except ValueError as exc:
                raise ExternalWebmailError(
                    "Mail server resolved to an invalid address"
                ) from exc
            if not address.is_global:
                raise ExternalWebmailError(
                    "Private, loopback and reserved mail server addresses are not allowed"
                )

    def normalized_config(
        self,
        *,
        address: str,
        username: str,
        password: str,
        display_name: str,
        imap_host: str,
        imap_port: int,
        imap_security: str,
        smtp_host: str,
        smtp_port: int,
        smtp_security: str,
    ) -> ExternalMailboxConfig:
        mailbox = (address or "").strip().lower()
        login = (username or mailbox).strip()
        if "@" not in mailbox or mailbox.startswith("@") or mailbox.endswith("@"):
            raise ExternalWebmailError("Enter a valid external mailbox address")
        if not login:
            raise ExternalWebmailError("Mailbox username is required")
        if not password:
            raise ExternalWebmailError("Mailbox password is required")
        if imap_port not in ALLOWED_IMAP_PORTS:
            raise ExternalWebmailError("IMAP port must be 143 or 993")
        if smtp_port not in ALLOWED_SMTP_PORTS:
            raise ExternalWebmailError("SMTP port must be 25, 465, 587 or 2525")
        imap_mode = (imap_security or "").strip().lower()
        smtp_mode = (smtp_security or "").strip().lower()
        if imap_mode not in ALLOWED_SECURITY or smtp_mode not in ALLOWED_SECURITY:
            raise ExternalWebmailError(
                "Only SSL/TLS or STARTTLS mail connections are allowed"
            )
        incoming_host = self._clean_host(imap_host)
        outgoing_host = self._clean_host(smtp_host)
        self.call_assert_public_host(incoming_host, imap_port)
        self.call_assert_public_host(outgoing_host, smtp_port)
        return ExternalMailboxConfig(
            address=mailbox,
            username=login,
            password=password,
            display_name=" ".join(
                (display_name or "").replace("\r", " ").replace("\n", " ").split()
            )[:255],
            imap_host=incoming_host,
            imap_port=imap_port,
            imap_security=imap_mode,
            smtp_host=outgoing_host,
            smtp_port=smtp_port,
            smtp_security=smtp_mode,
        )

    def test_account(self, config: ExternalMailboxConfig) -> None:
        imap = self.imap(config)
        try:
            imap.noop()
        finally:
            try:
                imap.logout()
            except Exception:
                pass
        smtp = self.smtp(config)
        try:
            smtp.noop()
        finally:
            try:
                smtp.quit()
            except Exception:
                try:
                    smtp.close()
                except Exception:
                    pass

    def create_session(self, config: ExternalMailboxConfig) -> str:
        self.call_test_account(config)
        token = secrets.token_urlsafe(48)
        payload = asdict(config)
        payload["password"] = self.encrypt_secret(config.password)
        payload["created_at"] = datetime.now(timezone.utc).isoformat()
        try:
            self.redis().setex(
                self._session_key(token),
                self.settings.webmail_session_ttl_seconds,
                json.dumps(payload, separators=(",", ":")),
            )
        except redis.RedisError as exc:
            raise ExternalWebmailError(
                "External webmail session store is unavailable"
            ) from exc
        return token

    def session_config(self, token: str) -> ExternalMailboxConfig:
        if not token:
            raise ExternalWebmailError("External webmail session is missing")
        try:
            raw = self.redis().get(self._session_key(token))
        except redis.RedisError as exc:
            raise ExternalWebmailError(
                "External webmail session store is unavailable"
            ) from exc
        if not raw:
            raise ExternalWebmailError("External webmail session expired")
        try:
            payload = json.loads(raw)
            return ExternalMailboxConfig(
                address=str(payload["address"]),
                username=str(payload["username"]),
                password=self.decrypt_secret(str(payload["password"])),
                display_name=str(payload.get("display_name") or ""),
                imap_host=str(payload["imap_host"]),
                imap_port=int(payload["imap_port"]),
                imap_security=str(payload["imap_security"]),
                smtp_host=str(payload["smtp_host"]),
                smtp_port=int(payload["smtp_port"]),
                smtp_security=str(payload["smtp_security"]),
            )
        except (KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:
            raise ExternalWebmailError("External webmail session is invalid") from exc

    def delete_session(self, token: str) -> None:
        if not token:
            return
        try:
            self.redis().delete(self._session_key(token))
        except redis.RedisError as exc:
            raise ExternalWebmailError(
                "External webmail session store is unavailable"
            ) from exc
