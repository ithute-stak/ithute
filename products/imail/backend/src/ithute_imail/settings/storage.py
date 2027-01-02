"""Mailbox display names, signature persistence and external profile updates."""

import json
from collections.abc import Callable
from dataclasses import dataclass

import redis

from ..errors import WebmailError


@dataclass(frozen=True)
class SignatureStore:
    redis_client: Callable

    def signature(self, address: str) -> str:
        try:
            return self.redis_client().get(f"webmail:signature:{address.lower()}") or ""
        except redis.RedisError as exc:
            raise WebmailError("Webmail preferences store is unavailable") from exc

    def save_signature(self, address: str, value: str) -> dict:
        from ..compose.markup import sanitize_signature_html

        safe = sanitize_signature_html(value)[:20000]
        try:
            self.redis_client().set(f"webmail:signature:{address.lower()}", safe)
        except redis.RedisError as exc:
            raise WebmailError("Webmail preferences store is unavailable") from exc
        return {"saved": True, "html": safe}


@dataclass(frozen=True)
class DisplayNames:
    redis: Callable

    def display_name(self, address: str) -> str:
        try:
            return (
                self.redis().get(f"webmail:display-name:{address.lower()}") or ""
            ).strip()
        except redis.RedisError as exc:
            raise WebmailError("Webmail preferences store is unavailable") from exc

    def save_display_name(self, address: str, value: str) -> dict:
        clean = " ".join((value or "").replace("\r", " ").replace("\n", " ").split())[
            :255
        ]
        key = f"webmail:display-name:{address.lower()}"
        try:
            if clean:
                self.redis().set(key, clean)
            else:
                self.redis().delete(key)
        except redis.RedisError as exc:
            raise WebmailError("Webmail preferences store is unavailable") from exc
        return {"saved": True, "display_name": clean}


def update_external_display_name(
    token: str,
    address: str,
    value: str,
    *,
    redis_client,
    session_key_for,
    profile_key_for,
) -> None:
    """Keep the active session and remembered account profile in sync."""
    try:
        store = redis_client()
        session_key = session_key_for(token)
        raw_session = store.get(session_key)
        if raw_session:
            session_payload = json.loads(raw_session)
            if isinstance(session_payload, dict):
                session_payload["display_name"] = value
                ttl = store.ttl(session_key)
                if ttl > 0:
                    store.setex(
                        session_key,
                        ttl,
                        json.dumps(session_payload, separators=(",", ":")),
                    )

        profile_key = profile_key_for(address)
        raw_profile = store.get(profile_key)
        if raw_profile:
            profile_payload = json.loads(raw_profile)
            if isinstance(profile_payload, dict):
                profile_payload["display_name"] = value
                store.set(
                    profile_key,
                    json.dumps(profile_payload, separators=(",", ":")),
                )
    except (redis.RedisError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise WebmailError("Webmail preferences store is unavailable") from exc
