import asyncio
import hashlib
import json
import logging
import os
import re
from datetime import UTC, datetime
from typing import Any

import redis
import redis.asyncio as async_redis

logger = logging.getLogger("app.services.mail_events")


def _bounded_env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        value = default
    return max(minimum, min(value, maximum))


STREAM_MAXLEN = _bounded_env_int("WEBMAIL_EVENT_STREAM_MAXLEN", 1000, 100, 10000)
POLL_SECONDS = _bounded_env_int("WEBMAIL_EVENT_POLL_SECONDS", 5, 3, 60)


def _mailbox_hash(address: str) -> str:
    return hashlib.sha256(address.strip().lower().encode("utf-8")).hexdigest()


def stream_key(address: str) -> str:
    return f"webmail:events:{_mailbox_hash(address)}"


def fingerprint_key(address: str) -> str:
    return f"webmail:event-fingerprint:{_mailbox_hash(address)}"


def probe_lock_key(address: str) -> str:
    return f"webmail:event-probe-lock:{_mailbox_hash(address)}"


def _event_fields(
    event_type: str, data: dict[str, Any] | None = None
) -> dict[str, str]:
    return {
        "type": event_type,
        "data": json.dumps(data or {}, separators=(",", ":"), ensure_ascii=False),
        "at": datetime.now(UTC).isoformat(),
    }


def mailbox_counts(_imap, address: str, password: str) -> list[dict[str, Any]]:
    """Minimal IMAP snapshot used by realtime detection; intentionally skips contact discovery."""
    client = _imap(address, password)
    try:
        status, data = client.list()
        if status != "OK" or not data:
            raise OSError("Mailbox listing unavailable")
        rows: list[dict[str, Any]] = []
        for item in data or []:
            text = (
                item.decode(errors="replace") if isinstance(item, bytes) else str(item)
            )
            attrs, _, tail = text.partition(")")
            if "\\noselect" in attrs.lower().split("(")[-1].split():
                continue
            # The remainder is a delimiter and a single (possibly quoted) name.
            parts = tail.strip().split(None, 1)
            if len(parts) != 2:
                raise OSError("Invalid mailbox listing")
            wire = parts[1]
            name = wire.strip('"')
            if not name or "\r" in wire or "\n" in wire:
                raise OSError("Invalid mailbox name")
            result_status, result = client.status(wire, "(MESSAGES UNSEEN)")
            values = (
                result[0].decode(errors="replace")
                if result_status == "OK" and result and result[0]
                else ""
            )
            counts = {
                kind.upper(): int(number)
                for kind, number in re.findall(
                    r"\b(MESSAGES|UNSEEN)\s+(\d+)\b",
                    values.rsplit("(", 1)[-1],
                    re.IGNORECASE,
                )
            }
            if (
                set(counts) != {"MESSAGES", "UNSEEN"}
                or counts["UNSEEN"] > counts["MESSAGES"]
            ):
                raise OSError("Incomplete mailbox status")
            rows.append(
                dict(name=name, messages=counts["MESSAGES"], unseen=counts["UNSEEN"])
            )
        if not rows:
            raise OSError("No selectable mailboxes")
        return sorted(rows, key=lambda row: row["name"])
    finally:
        try:
            client.logout()
        except Exception:  # noqa: BLE001, S110 - logout is best effort
            pass


def publish_mail_event(
    redis_url, address: str, event_type: str, data: dict[str, Any] | None = None
) -> str | None:
    """Best-effort event publication. Mail actions must not fail if realtime fanout is unavailable."""
    client: redis.Redis | None = None
    try:
        client = redis.Redis.from_url(redis_url, decode_responses=True)
        return client.xadd(
            stream_key(address),
            _event_fields(event_type, data),
            maxlen=STREAM_MAXLEN,
            approximate=True,
        )
    except redis.RedisError:
        logger.warning("webmail realtime event publication failed", exc_info=True)
        return None
    finally:
        if client is not None:
            try:
                client.close()
            except redis.RedisError:
                pass


class MailEventStream:
    def __init__(self, address: str, *, redis_url: str, counts):
        self._counts = counts
        self.address = address.strip().lower()
        self.client = async_redis.Redis.from_url(redis_url, decode_responses=True)

    async def close(self) -> None:
        await self.client.aclose()

    async def read(
        self, last_id: str = "$", block_ms: int | None = None
    ) -> list[dict[str, Any]]:
        timeout = block_ms if block_ms is not None else POLL_SECONDS * 1000
        rows = await self.client.xread(
            {stream_key(self.address): last_id}, count=50, block=timeout
        )
        result: list[dict[str, Any]] = []
        for _key, entries in rows:
            for event_id, fields in entries:
                try:
                    data = json.loads(fields.get("data") or "{}")
                except json.JSONDecodeError:
                    data = {}
                result.append(
                    {
                        "id": event_id,
                        "type": fields.get("type") or "mailbox.changed",
                        "at": fields.get("at") or "",
                        "data": data,
                    }
                )
        return result

    async def probe_mailbox(self, password: str) -> dict[str, Any] | None:
        """Detect external IMAP changes; one connection probes each mailbox per poll window."""
        try:
            acquired = await self.client.set(
                probe_lock_key(self.address), "1", nx=True, ex=POLL_SECONDS
            )
        except redis.RedisError:
            logger.debug("webmail event probe lock unavailable", exc_info=True)
            return None
        if not acquired:
            return None

        try:
            counts = await asyncio.to_thread(self._counts, self.address, password)
        except Exception:
            logger.debug("webmail event IMAP probe failed", exc_info=True)
            return None

        snapshot = {"folders": counts}
        encoded = json.dumps(
            snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
        key = fingerprint_key(self.address)
        try:
            previous = await self.client.get(key)
            event = None
            if previous is not None and previous != encoded:
                channel = stream_key(self.address)
                fields = _event_fields("mailbox.changed", snapshot)
                try:
                    event_id = await self.client.xadd(
                        channel, fields, maxlen=STREAM_MAXLEN, approximate=True
                    )
                except (redis.ConnectionError, redis.TimeoutError):
                    # The server may have accepted the append. Only the exact
                    # event, including its timestamp, can confirm this attempt.
                    tail = await self.client.xrevrange(channel, count=1)
                    if (
                        not isinstance(tail, (tuple, list))
                        or not tail
                        or tail[0][1] != fields
                    ):
                        raise
                    event_id = tail[0][0]
                event = {"id": event_id, "type": "mailbox.changed", "data": snapshot}
            # Do not suppress a retry when the stream write failed. A lost
            # acknowledgement can repeat an invalidation, never a mail action.
            await self.client.set(key, encoded, ex=86400)
            return event
        except redis.RedisError:
            logger.debug("webmail event fingerprint update failed", exc_info=True)
        return None
