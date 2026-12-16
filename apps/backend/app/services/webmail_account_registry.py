"""Internal registry foundation. Not exposed by HTTP routes yet."""
import json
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
_PRUNE = """
local raw = redis.call('GET', KEYS[1])
if not raw then return false end
local entries = cjson.decode(raw)
for id, entry in pairs(entries) do
  if redis.call('GET', entry.owner_key) ~= KEYS[1] or redis.call('EXISTS', entry.session_key) == 0 then
    if redis.call('GET', entry.owner_key) == KEYS[1] then
      redis.call('DEL', entry.owner_key)
    end
    entries[id] = nil
  end
end
local cleaned = cjson.encode(entries)
redis.call('SET', KEYS[1], cleaned, 'KEEPTTL')
return cleaned
"""

_ADD = """
local raw = redis.call('GET', KEYS[1])
if not raw then return 0 end
local entries = cjson.decode(raw)
local count = 0
for id, entry in pairs(entries) do
  if redis.call('GET', entry.owner_key) ~= KEYS[1] or redis.call('EXISTS', entry.session_key) == 0 then
    if redis.call('GET', entry.owner_key) == KEYS[1] then
      redis.call('DEL', entry.owner_key)
    end
    entries[id] = nil
  end
end
redis.call('SET', KEYS[1], cjson.encode(entries), 'KEEPTTL')
for _, entry in pairs(entries) do
  count = count + 1
  if entry.address == ARGV[2] then return -1 end
end
if count >= tonumber(ARGV[4]) then return -2 end
if redis.call('EXISTS', KEYS[2]) == 0 then return -3 end
if redis.call('EXISTS', KEYS[3]) == 1 then return -4 end
local ttl = math.min(redis.call('PTTL', KEYS[2]), redis.call('PTTL', KEYS[1]))
if ttl <= 0 then return -3 end
redis.call('PEXPIRE', KEYS[2], ttl)
redis.call('SET', KEYS[3], KEYS[1], 'PX', ttl)
entries[ARGV[1]] = {address=ARGV[2], token=ARGV[3], session_key=KEYS[2], owner_key=KEYS[3]}
redis.call('SET', KEYS[1], cjson.encode(entries), 'KEEPTTL')
return 1
"""


def _owner_key(token: str) -> str:
    return 'webmail:account-owner:' + hash_token(token)


def register_authenticated_session(registry: str, session_token: str) -> str:
    address, _ = session_credentials(session_token)
    account_id = secrets.token_urlsafe(32)
    try:
        result = _redis().eval(_ADD, 3, _key(registry), _session_key(session_token), _owner_key(session_token),
                               account_id, address, session_token, MAX_ACCOUNTS)
    except redis.RedisError as exc:
        raise WebmailError("Account registry unavailable") from exc
    if result != 1:
        raise WebmailError("Account registration rejected")
    return account_id


def _entries(registry: str) -> dict:
    try:
        raw = _redis().eval(_PRUNE, 1, _key(registry))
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
    try:
        if _redis().get(_owner_key(entry['token'])) != _key(registry):
            raise WebmailError('Account session not authorized')
    except redis.RedisError as exc:
        raise WebmailError('Account registry unavailable') from exc
    address, password = session_credentials(entry["token"])
    if address != entry["address"]:
        raise WebmailError("Account session identity mismatch")
    return address, password


def list_accounts(registry: str) -> list[dict]:
    return [{"id": account_id, "address": entry["address"]}
            for account_id, entry in _entries(registry).items()]


# Atomic removal checks ownership before deleting the underlying session.
_REVOKE = """
local raw = redis.call('GET', KEYS[1])
if not raw then return 0 end
local entries = cjson.decode(raw)
local count = 0
for id, entry in pairs(entries) do
  if ARGV[1] == '' or id == ARGV[1] then
    if entry.owner_key and redis.call('GET', entry.owner_key) == KEYS[1] then
      redis.call('DEL', entry.session_key, entry.owner_key)
    end
    entries[id] = nil
    count = count + 1
  end
end
if ARGV[1] == '' then
  redis.call('DEL', KEYS[1])
else
  redis.call('SET', KEYS[1], cjson.encode(entries), 'KEEPTTL')
end
return count
"""


def revoke_account(registry: str, account_id: str) -> bool:
    if not _ID.fullmatch(account_id):
        raise WebmailError("Invalid account ID")
    try:
        return bool(_redis().eval(_REVOKE, 1, _key(registry), account_id))
    except redis.RedisError as exc:
        raise WebmailError("Account registry unavailable") from exc


def revoke_registry(registry: str) -> int:
    try:
        return int(_redis().eval(_REVOKE, 1, _key(registry), ""))
    except redis.RedisError as exc:
        raise WebmailError("Account registry unavailable") from exc

