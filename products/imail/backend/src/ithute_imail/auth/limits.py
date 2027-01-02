import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import redis


class SecurityControlUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class LoginLimits:
    redis: Callable
    settings: Any

    def _identity(self, address: str, client_ip: str) -> str:
        material = f"{address.strip().lower()}|{client_ip.strip()}".encode("utf-8")
        return hashlib.sha256(material).hexdigest()

    def _attempt_key(self, address: str, client_ip: str) -> str:
        return f"security:webmail:login:attempts:{self._identity(address, client_ip)}"

    def _lock_key(self, address: str, client_ip: str) -> str:
        return f"security:webmail:login:locked:{self._identity(address, client_ip)}"

    def webmail_login_allowed(self, address: str, client_ip: str) -> tuple[bool, int]:
        """Return whether a mailbox login is allowed and remaining lock seconds.

        Keys contain only a SHA-256 digest of address+IP, so Redis does not retain
        plaintext mailbox identifiers as part of the abuse-control namespace.
        """
        try:
            ttl = self.redis().ttl(self._lock_key(address, client_ip))
        except redis.RedisError as exc:
            raise SecurityControlUnavailable(
                "Login security controls are unavailable"
            ) from exc
        return ttl <= 0, max(ttl, 0)

    def record_webmail_login_failure(
        self, address: str, client_ip: str
    ) -> tuple[int, bool]:
        try:
            client = self.redis()
            key = self._attempt_key(address, client_ip)
            count = client.incr(key)
            if count == 1:
                client.expire(key, self.settings.webmail_login_window_seconds)
            locked = count >= self.settings.webmail_login_max_attempts
            if locked:
                pipe = client.pipeline(transaction=True)
                pipe.setex(
                    self._lock_key(address, client_ip),
                    self.settings.webmail_login_lock_seconds,
                    "1",
                )
                pipe.delete(key)
                pipe.execute()
            return int(count), locked
        except redis.RedisError as exc:
            raise SecurityControlUnavailable(
                "Login security controls are unavailable"
            ) from exc

    def clear_webmail_login_failures(self, address: str, client_ip: str) -> None:
        try:
            client = self.redis()
            client.delete(
                self._attempt_key(address, client_ip),
                self._lock_key(address, client_ip),
            )
        except redis.RedisError as exc:
            raise SecurityControlUnavailable(
                "Login security controls are unavailable"
            ) from exc
