import json
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import formataddr
from typing import Any

import redis

from ..errors import WebmailError
from ..settings.storage import DisplayNames


@dataclass(frozen=True)
class HostedSessions:
    close_imap: Callable
    imap: Callable
    redis: Callable
    call_authenticate: Callable
    decrypt_secret: Callable
    encrypt_secret: Callable
    hash_token: Callable
    settings: Any

    def _session_key(self, token: str) -> str:
        return f"webmail:session:{self.hash_token(token)}"

    def _transport_key(self, address: str) -> str:
        return f"webmail:transport:{address.strip().lower()}"

    def _mail_transport(self, address: str) -> dict:
        defaults = {
            "imap_host": self.settings.webmail_imap_host,
            "imap_port": self.settings.webmail_imap_port,
            "smtp_host": self.settings.webmail_smtp_host,
            "smtp_port": self.settings.webmail_smtp_port,
        }
        try:
            raw = self.redis().get(self._transport_key(address))
        except redis.RedisError:
            return defaults
        if not raw:
            return defaults
        try:
            payload = json.loads(raw)
            imap_port = int(payload.get("imap_port") or defaults["imap_port"])
            smtp_port = int(payload.get("smtp_port") or defaults["smtp_port"])
            return {
                "imap_host": str(payload.get("imap_host") or defaults["imap_host"]),
                "imap_port": imap_port
                if 1 <= imap_port <= 65535
                else defaults["imap_port"],
                "smtp_host": str(payload.get("smtp_host") or defaults["smtp_host"]),
                "smtp_port": smtp_port
                if 1 <= smtp_port <= 65535
                else defaults["smtp_port"],
            }
        except (TypeError, ValueError, json.JSONDecodeError):
            return defaults

    def authenticate(
        self,
        address: str,
        password: str,
        *,
        imap_host: str | None = None,
        imap_port: int | None = None,
    ) -> None:
        client = self.imap(address, password, imap_host, imap_port)
        try:
            client.noop()
        finally:
            self.close_imap(client)

    def create_session(
        self,
        address: str,
        password: str,
        *,
        remember_me: bool = False,
        imap_host: str | None = None,
        imap_port: int | None = None,
        smtp_host: str | None = None,
        smtp_port: int | None = None,
    ) -> str:
        self.call_authenticate(
            address, password, imap_host=imap_host, imap_port=imap_port
        )
        ttl = (
            max(self.settings.webmail_session_ttl_seconds, 30 * 86400)
            if remember_me
            else self.settings.webmail_session_ttl_seconds
        )
        token = secrets.token_urlsafe(48)
        payload = json.dumps(
            {
                "address": address.strip().lower(),
                "password": self.encrypt_secret(password),
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
            separators=(",", ":"),
        )
        try:
            store = self.redis()
            store.setex(self._session_key(token), ttl, payload)
            if imap_host or smtp_host:
                transport = {
                    "imap_host": imap_host or self.settings.webmail_imap_host,
                    "imap_port": imap_port or self.settings.webmail_imap_port,
                    "smtp_host": smtp_host or self.settings.webmail_smtp_host,
                    "smtp_port": smtp_port or self.settings.webmail_smtp_port,
                }
                store.setex(
                    self._transport_key(address),
                    max(ttl, store.ttl(self._transport_key(address))),
                    json.dumps(transport, separators=(",", ":")),
                )
        except redis.RedisError as exc:
            raise WebmailError("Webmail session store is unavailable") from exc
        return token

    def session_credentials(self, token: str) -> tuple[str, str]:
        if not token:
            raise WebmailError("Webmail session is missing")
        try:
            raw = self.redis().get(self._session_key(token))
        except redis.RedisError as exc:
            raise WebmailError("Webmail session store is unavailable") from exc
        if not raw:
            raise WebmailError("Webmail session expired")
        try:
            payload = json.loads(raw)
            address = str(payload["address"])
            password = self.decrypt_secret(str(payload["password"]))
        except (KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:
            raise WebmailError("Webmail session is invalid") from exc
        return address, password

    def delete_session(self, token: str) -> None:
        if not token:
            return
        try:
            self.redis().delete(self._session_key(token))
        except redis.RedisError as exc:
            raise WebmailError("Webmail session store is unavailable") from exc

    def display_name(self, address: str) -> str:
        return DisplayNames(self.redis).display_name(address)

    def save_display_name(self, address: str, value: str) -> dict:
        return DisplayNames(self.redis).save_display_name(address, value)

    def sender_header(self, address: str) -> str:
        name = self.display_name(address)
        return formataddr((name, address)) if name else address
