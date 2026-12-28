import json
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

import redis


class MailOAuthError(RuntimeError):
    pass


@dataclass(frozen=True)
class OAuthState:
    redis: Callable
    hash_token: Callable
    provider_config: Callable

    def _state_key(self, state: str) -> str:
        return f"webmail:oauth-state:{self.hash_token(state)}"

    def begin_oauth(
        self, provider: str, mailbox_id: str, return_to: str = "/webmail/accounts"
    ) -> dict[str, str]:
        config = self.provider_config(provider)
        if not config.configured:
            raise MailOAuthError(
                f"{config.name} OAuth is not configured on this Ithute Mail installation"
            )

        state = secrets.token_urlsafe(40)
        nonce = secrets.token_urlsafe(32)
        payload = {
            "provider": config.key,
            "mailbox_id": mailbox_id,
            "return_to": return_to
            if return_to.startswith("/webmail")
            else "/webmail/accounts",
            "nonce": nonce,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            self.redis().setex(
                self._state_key(state), 600, json.dumps(payload, separators=(",", ":"))
            )
        except redis.RedisError as exc:
            raise MailOAuthError("OAuth state store is unavailable") from exc

        params: dict[str, str] = {
            "client_id": config.client_id,
            "redirect_uri": config.redirect_uri,
            "response_type": "code",
            "scope": " ".join(config.scopes),
            "state": state,
            "nonce": nonce,
        }
        if config.key == "google":
            params.update(
                {
                    "access_type": "offline",
                    "prompt": "consent",
                    "include_granted_scopes": "true",
                }
            )
        else:
            params.update({"response_mode": "query", "prompt": "select_account"})
        return {
            "authorization_url": f"{config.authorize_url}?{urlencode(params)}",
            "state": state,
        }

    def consume_state(self, state: str) -> dict[str, Any]:
        if not state:
            raise MailOAuthError("OAuth state is missing")
        key = self._state_key(state)
        try:
            pipe = self.redis().pipeline()
            pipe.get(key)
            pipe.delete(key)
            raw, _ = pipe.execute()
        except redis.RedisError as exc:
            raise MailOAuthError("OAuth state store is unavailable") from exc
        if not raw:
            raise MailOAuthError("OAuth request expired or was already used")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise MailOAuthError("OAuth request state is invalid") from exc
        if (
            not isinstance(payload, dict)
            or not payload.get("mailbox_id")
            or not payload.get("provider")
        ):
            raise MailOAuthError("OAuth request state is invalid")
        return payload
