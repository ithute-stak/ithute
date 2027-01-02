"""Mailbox-scoped contact persistence, presence, discovery and relationship updates."""

import imaplib
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses
from uuid import uuid4

import redis

CONTACT_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CONTACT_SCAN_LIMIT = 100
PRESENCE_TTL_SECONDS = 90
PUBLIC_SHARED_DOMAINS = {
    "gmail.com",
    "googlemail.com",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "yahoo.com",
    "icloud.com",
    "me.com",
    "proton.me",
    "protonmail.com",
}


def _contact_meta_key(address: str) -> str:
    return f"webmail:contacts-meta:{address.lower()}"


def _contact_domain(value: str) -> str:
    normal = _normal_contact(value)
    return normal.rsplit("@", 1)[-1] if "@" in normal else ""


def _shared_contacts_key(address: str) -> str:
    return f"webmail:shared-contacts:{_contact_domain(address)}"


def _relationship_key(kind: str, address: str, email_address: str) -> str:
    return f"webmail:relationship:{kind}:{_normal_contact(address)}:{_normal_contact(email_address)}"


def _chat_key(left: str, right: str) -> str:
    first, second = sorted([_normal_contact(left), _normal_contact(right)])
    return f"webmail:chat:{first}:{second}"


def _normal_contact(value: str) -> str:
    return (value or "").strip().lower()


def _clean_name(value: str) -> str:
    return " ".join((value or "").replace("\r", " ").replace("\n", " ").split())[:255]


def _contact_metadata(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else {}
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}


def _presence_key(address: str) -> str:
    return f"webmail:presence:{_normal_contact(address)}"


def _revision_key(address: str) -> str:
    return f"webmail:relationship-revision:{_normal_contact(address)}"


class ContactStore:
    """Resolve the host's configured Redis client per operation, never cache a mailbox."""

    def __init__(
        self, client: Callable[[], redis.Redis], error: type[Exception] = RuntimeError
    ):
        self._redis = client
        self.error = error

    def _learn_contact(
        self,
        address: str,
        email_address: str,
        display_name: str = "",
        source: str = "automatic",
    ) -> dict | None:
        owner = _normal_contact(address)
        email_address = _normal_contact(email_address)
        if not CONTACT_RE.fullmatch(email_address) or email_address == owner:
            return None

        source = source if source in {"incoming", "outgoing", "manual"} else "automatic"
        now = datetime.now(UTC).isoformat()
        name = _clean_name(display_name)
        try:
            store = self._redis()
            contacts_key = f"webmail:contacts:{owner}"
            meta_key = _contact_meta_key(owner)
            existing_name = store.hget(contacts_key, email_address) or ""
            meta = _contact_metadata(store.hget(meta_key, email_address))
            sources = {str(item) for item in meta.get("sources", []) if item}
            if not sources and existing_name:
                sources.add("manual")
            sources.add(source)
            if existing_name and "manual" in sources or not name:
                name = existing_name
            store.hset(contacts_key, email_address, name)
            owner_domain = _contact_domain(owner)
            if owner_domain and owner_domain not in PUBLIC_SHARED_DOMAINS:
                store.hset(_shared_contacts_key(owner), email_address, name)
            store.hset(
                meta_key,
                email_address,
                json.dumps(
                    {
                        "sources": sorted(sources),
                        "last_seen": now,
                        "interactions": int(meta.get("interactions", 0) or 0) + 1,
                        "pinned": bool(meta.get("pinned", False)),
                    },
                    separators=(",", ":"),
                ),
            )
        except redis.RedisError as exc:
            raise self.error("Webmail contacts store is unavailable") from exc
        return {
            "saved": True,
            "email": email_address,
            "name": name,
            "sources": sorted(sources),
            "last_seen": now,
        }

    def learn_contacts_from_headers(
        self, address: str, headers: list[str], source: str
    ) -> int:
        learned = 0
        for display_name, email_address in getaddresses(
            [item for item in headers if item]
        ):
            if self._learn_contact(address, email_address, display_name, source):
                learned += 1
        return learned

    def touch_presence(self, address: str) -> None:
        try:
            self._redis().setex(
                _presence_key(address),
                PRESENCE_TTL_SECONDS,
                datetime.now(UTC).isoformat(),
            )
        except redis.RedisError:
            pass

    def contact_presence(self, addresses: list[str]) -> dict[str, bool]:
        clean = [
            _normal_contact(value) for value in addresses if _normal_contact(value)
        ]
        if not clean:
            return {}
        try:
            values = self._redis().mget([_presence_key(value) for value in clean])
        except redis.RedisError:
            return {value: False for value in clean}
        return {value: bool(values[index]) for index, value in enumerate(clean)}

    def relationship_changes(self, address: str, email: str | None, since: str) -> dict:
        """Read the revision first so a concurrent write is replayed on the next tick."""
        try:
            store = self._redis()
            revision = store.get(_revision_key(address)) or "initial"
            if since == revision or not email:
                return {"revision": revision}
            meta = _contact_metadata(
                store.hget(
                    _contact_meta_key(_normal_contact(address)), _normal_contact(email)
                )
            )
            return {
                "revision": revision,
                "pinned": bool(meta.get("pinned")),
                "notes": self.relationship_notes(address, email),
                "tasks": self.relationship_tasks(address, email),
            }
        except redis.RedisError as exc:
            raise self.error("Webmail relationship store is unavailable") from exc

    def set_contact_pinned(
        self, address: str, email_address: str, pinned: bool
    ) -> dict:
        owner = _normal_contact(address)
        email_address = _normal_contact(email_address)
        if not CONTACT_RE.fullmatch(email_address):
            raise self.error("Invalid contact email address")
        try:
            store = self._redis()
            meta_key = _contact_meta_key(owner)
            meta = _contact_metadata(store.hget(meta_key, email_address))
            meta["pinned"] = bool(pinned)
            pipe = store.pipeline()
            pipe.hset(meta_key, email_address, json.dumps(meta, separators=(",", ":")))
            pipe.set(_revision_key(owner), uuid4().hex)
            pipe.execute()
        except redis.RedisError as exc:
            raise self.error("Webmail contacts store is unavailable") from exc
        return {"email": email_address, "pinned": bool(pinned)}

    def shared_contacts(self, address: str) -> list[dict]:
        owner_domain = _contact_domain(address)
        if not owner_domain or owner_domain in PUBLIC_SHARED_DOMAINS:
            return []
        try:
            raw = self._redis().hgetall(_shared_contacts_key(address))
        except redis.RedisError as exc:
            raise self.error("Webmail contacts store is unavailable") from exc
        return [
            {
                "email": email_address,
                "name": display_name,
                "domain": _contact_domain(email_address),
            }
            for email_address, display_name in sorted(raw.items())
        ][:200]

    def add_relationship_note(
        self, address: str, email_address: str, text: str
    ) -> dict:
        clean = " ".join((text or "").replace("\r", " ").replace("\n", " ").split())[
            :2000
        ]
        if not clean:
            raise self.error("Note cannot be empty")
        item = {"text": clean, "created_at": datetime.now(UTC).isoformat()}
        try:
            store = self._redis()
            key = _relationship_key("notes", address, email_address)
            pipe = store.pipeline()
            pipe.lpush(key, json.dumps(item, separators=(",", ":")))
            pipe.ltrim(key, 0, 99)
            pipe.set(_revision_key(address), uuid4().hex)
            pipe.execute()
        except redis.RedisError as exc:
            raise self.error("Webmail relationship store is unavailable") from exc
        return item

    def relationship_notes(self, address: str, email_address: str) -> list[dict]:
        try:
            rows = self._redis().lrange(
                _relationship_key("notes", address, email_address), 0, 99
            )
        except redis.RedisError as exc:
            raise self.error("Webmail relationship store is unavailable") from exc
        return [_contact_metadata(row) for row in rows if _contact_metadata(row)]

    def add_relationship_task(
        self, address: str, email_address: str, text: str, due_at: str = ""
    ) -> dict:
        clean = " ".join((text or "").replace("\r", " ").replace("\n", " ").split())[
            :1000
        ]
        if not clean:
            raise self.error("Task cannot be empty")
        now = datetime.now(UTC)
        item = {
            "id": f"{int(now.timestamp() * 1000)}",
            "text": clean,
            "due_at": (due_at or "")[:64],
            "completed": False,
            "created_at": now.isoformat(),
        }
        try:
            store = self._redis()
            key = _relationship_key("tasks", address, email_address)
            pipe = store.pipeline()
            pipe.lpush(key, json.dumps(item, separators=(",", ":")))
            pipe.ltrim(key, 0, 99)
            pipe.set(_revision_key(address), uuid4().hex)
            pipe.execute()
        except redis.RedisError as exc:
            raise self.error("Webmail relationship store is unavailable") from exc
        return item

    def relationship_tasks(self, address: str, email_address: str) -> list[dict]:
        try:
            rows = self._redis().lrange(
                _relationship_key("tasks", address, email_address), 0, 99
            )
        except redis.RedisError as exc:
            raise self.error("Webmail relationship store is unavailable") from exc
        return [_contact_metadata(row) for row in rows if _contact_metadata(row)]

    def internal_chat_messages(self, address: str, peer: str) -> list[dict]:
        if _contact_domain(address) != _contact_domain(peer):
            return []
        try:
            rows = self._redis().lrange(_chat_key(address, peer), -100, -1)
        except redis.RedisError as exc:
            raise self.error("Internal chat store is unavailable") from exc
        return [_contact_metadata(row) for row in rows if _contact_metadata(row)]

    def send_internal_chat(self, address: str, peer: str, text: str) -> dict:
        if _contact_domain(address) != _contact_domain(peer):
            raise self.error(
                "Internal chat is only available between mailboxes on the same company domain"
            )
        clean = " ".join((text or "").replace("\r", " ").replace("\n", " ").split())[
            :4000
        ]
        if not clean:
            raise self.error("Chat message cannot be empty")
        item = {
            "from": _normal_contact(address),
            "to": _normal_contact(peer),
            "text": clean,
            "created_at": datetime.now(UTC).isoformat(),
        }
        try:
            store = self._redis()
            key = _chat_key(address, peer)
            store.rpush(key, json.dumps(item, separators=(",", ":")))
            store.ltrim(key, -100, -1)
        except redis.RedisError as exc:
            raise self.error("Internal chat store is unavailable") from exc
        return item

    def contacts(self, address: str, query: str = "") -> list[dict]:
        owner = address.lower()
        try:
            store = self._redis()
            raw = store.hgetall(f"webmail:contacts:{owner}")
            meta_raw = store.hgetall(_contact_meta_key(owner))
        except redis.RedisError as exc:
            raise self.error("Webmail contacts store is unavailable") from exc
        q = query.strip().lower()
        rows = []
        for email_address, display_name in raw.items():
            if q and q not in email_address.lower() and q not in display_name.lower():
                continue
            meta = _contact_metadata(meta_raw.get(email_address))
            sources = [str(item) for item in meta.get("sources", []) if item]
            if not sources:
                sources = ["manual"]
            rows.append(
                {
                    "email": email_address,
                    "name": display_name,
                    "sources": sources,
                    "last_seen": str(meta.get("last_seen") or ""),
                    "interactions": int(meta.get("interactions", 0) or 0),
                    "pinned": bool(meta.get("pinned", False)),
                    "domain": _contact_domain(email_address),
                }
            )
        return sorted(
            rows,
            key=lambda row: (
                row["last_seen"],
                row["name"].lower(),
                row["email"].lower(),
            ),
            reverse=True,
        )[:100]

    def save_contact(
        self, address: str, email_address: str, display_name: str = ""
    ) -> dict:
        result = self._learn_contact(address, email_address, display_name, "manual")
        if not result:
            raise self.error("Invalid contact email address")
        return result

    def _scan_contact_folder(
        self, client: imaplib.IMAP4, address: str, folder: str, source: str
    ) -> None:
        status, _ = client.select(folder, readonly=True)
        if status != "OK":
            return
        status, data = client.uid("search", None, "ALL")
        if status != "OK" or not data or not data[0]:
            return
        uids = data[0].decode(errors="replace").split()[-CONTACT_SCAN_LIMIT:]
        if not uids:
            return
        status, fetched = client.uid(
            "fetch", ",".join(uids), "(BODY.PEEK[HEADER.FIELDS (FROM REPLY-TO TO CC)])"
        )
        if status != "OK" or not fetched:
            return
        for part in fetched:
            if not isinstance(part, tuple) or len(part) != 2 or not part[1]:
                continue
            try:
                parsed = BytesParser(policy=policy.default).parsebytes(part[1])
            except Exception:  # noqa: BLE001, S112 - skip malformed MIME headers
                continue
            if source == "outgoing":
                headers = [str(parsed.get("To") or ""), str(parsed.get("Cc") or "")]
            else:
                headers = [
                    str(parsed.get("From") or ""),
                    str(parsed.get("Reply-To") or ""),
                ]
            try:
                self.learn_contacts_from_headers(address, headers, source)
            except self.error:
                return
