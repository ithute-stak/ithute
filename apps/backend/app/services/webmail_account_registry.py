"""Internal registry foundation. Not exposed by HTTP routes yet."""
import re
import secrets

import redis

from app.core.security import hash_token
from app.services.webmail import WebmailError, _redis, _session_key, session_credentials

MAX_ACCOUNTS = 5
REGISTRY_TTL = 8 * 3600
_ID = re.compile(r"^[A-Za-z0-9_-]{32,128}$")


def _key(registry: str) -> str:
    if not _ID.fullmatch(registry):
        raise WebmailError("Invalid account registry")
    return "webmail:accounts:" + hash_token(registry)


def create_registry() -> str:
    token = secrets.token_urlsafe(48)
    try:
        if not _redis().set(_key(token), "{}", ex=REGISTRY_TTL, nx=True):
            raise WebmailError("Unable to create account registry")
    except redis.RedisError as exc:
        raise WebmailError("Account registry unavailable") from exc
    return token


# A registry owns newly created session tokens exclusively. Callers must not
# transfer a token from another registry or the legacy cookie.
_ADD = """
local raw = redis.call('GET', KEYS[1])
if not raw then return 0 end
local entries = cjson.decode(raw)
local count = 0
for _, entry in pairs(entries) do
  count = count + 1
  if entry.address == ARGV[2] then return -1 end
end
if count >= tonumber(ARGV[4]) then return -2 end
if redis.call('EXISTS', KEYS[2]) == 0 then return -3 end
entries[ARGV[1]] = {address=ARGV[2], token=ARGV[3]}
redis.call('SET', KEYS[1], cjson.encode(entries), 'KEEPTTL')
return 1
"""


def register_authenticated_session(registry: str, session_token: str) -> str:
    address, _ = session_credentials(session_token)
    account_id = secrets.token_urlsafe(32)
    try:
        result = _redis().eval(_ADD, 2, _key(registry), _session_key(session_token),
                               account_id, address, session_token, MAX_ACCOUNTS)
    except redis.RedisError as exc:
        raise WebmailError("Account registry unavailable") from exc
    if result != 1:
        raise WebmailError("Account registration rejected")
    return account_id


def _entries(registry: str) -> dict:
    import json
    try:
        raw = _redis().get(_key(registry))
        if raw is None:
            raise WebmailError("Account registry expired")
        entries = json.loads(raw)
        if not isinstance(entries, dict):
            raise WebmailError("Invalid account registry")
        return entries
    except (redis.RedisError, ValueError) as exc:
        raise WebmailError("Account registry unavailable") from exc


def resolve_account(registry: str, account_id: str) -> tuple[str, str]:
    entry = _entries(registry).get(account_id)
    if not entry:
        raise WebmailError("Account session not authorized")
    address, password = session_credentials(entry["token"])
    if address != entry["address"]:
        raise WebmailError("Account session identity mismatch")
    return address, password


def list_accounts(registry: str) -> list[dict]:
    return [{"id": account_id, "address": entry["address"]}
            for account_id, entry in _entries(registry).items()]


# Revocation and expiry cleanup require a separate atomic implementation
# before this registry may be exposed to HTTP clients.
