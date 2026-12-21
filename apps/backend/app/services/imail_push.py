"""Session-bound, payload-free Web Push for the hosted mobile inbox."""
import asyncio
import base64
from contextlib import asynccontextmanager, suppress
import json
import logging
import re
import time

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from redis.exceptions import WatchError

from app.core.security import decrypt_secret, encrypt_secret, hash_token
from app.services.webmail import _close_imap, _imap, _redis, _session_key

logger = logging.getLogger(__name__)
DUE = "imail:push:due"
SIGNER = "imail:push:vapid"
INTERVAL = 90
# Only browser push services. No custom hosts, credentials, ports or redirects.
PROVIDERS = {
    "fcm.googleapis.com": ("/fcm/send/", "/wp/"),
    "updates.push.services.mozilla.com": ("/wpush/v2/", "/wpush/v1/"),
    "web.push.apple.com": ("/",),
}


def origin(endpoint):
    for host, paths in PROVIDERS.items():
        base = "https://" + host
        for path in paths:
            prefix = base + path
            if endpoint.startswith(prefix) and re.fullmatch(r"[a-zA-Z0-9_:=.~-]{16,2048}", endpoint[len(prefix):]):
                return base
    raise ValueError("Unsupported browser push service")


def signing_key(store):
    raw = store.get(SIGNER)
    if not raw:
        key = ec.generate_private_key(ec.SECP256R1())
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode()
        store.set(SIGNER, encrypt_secret(pem), nx=True)
        raw = store.get(SIGNER)
    return serialization.load_pem_private_key(decrypt_secret(raw).encode(), password=None)


def public_key(key):
    data = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def send(store, endpoint):
    audience = origin(endpoint)
    key = signing_key(store)
    token = jwt.encode({"aud": audience, "exp": int(time.time()) + 600,
                        "sub": "mailto:info@ithute.co.ls"}, key, algorithm="ES256")
    # Empty push wakes the worker. No mailbox data is sent to the provider.
    response = httpx.post(endpoint, content=b"", timeout=8, follow_redirects=False,
                          headers={"TTL": "60", "Authorization": f"vapid t={token}, k={public_key(key)}"})
    return response.status_code


def inbox(address, password, previous=None):
    client = _imap(address, password)
    try:
        status, rows = client.status("INBOX", "(UIDVALIDITY UIDNEXT UNSEEN)")
        if status != "OK" or not rows or not rows[0]:
            raise RuntimeError("Inbox status unavailable")
        fields = dict(re.findall(rb"(UIDVALIDITY|UIDNEXT|UNSEEN)\s+(\d+)", rows[0].upper()))
        current = [int(fields[k]) for k in (b"UIDVALIDITY", b"UIDNEXT", b"UNSEEN")]
        if previous and arrived(previous, current):
            selected, _ = client.select("INBOX", readonly=True)
            if selected != "OK":
                raise RuntimeError("Inbox unavailable")
            result, found = client.uid("search", None, "UNSEEN", "UID", f"{previous[1]}:{current[1] - 1}")
            if result != "OK":
                raise RuntimeError("Unread check unavailable")
            if not found or not found[0]:
                current[2] = 0
        return current
    finally:
        _close_imap(client)


def arrived(old, new):
    return old[0] == new[0] and new[1] > old[1] and new[2] > 0


def record_key(token):
    return "imail:push:subscription:" + hash_token(token)


def register(store, token, endpoint, credentials):
    origin(endpoint)
    baseline = inbox(*credentials)
    session = _session_key(token)
    ttl = store.ttl(session)
    if ttl <= 0:
        raise ValueError("Session expired")
    name = record_key(token)
    owner = "imail:push:owner:" + hash_token(endpoint)
    value = json.dumps({"session": session, "owner": owner, "target": encrypt_secret(endpoint), "last": baseline})
    with store.pipeline() as pipe:
        pipe.set(name, value, ex=ttl)
        pipe.set(owner, name, ex=ttl)
        pipe.zadd(DUE, {name: time.time() + INTERVAL})
        pipe.execute()


def revoke(store, token):
    name = record_key(token)
    with store.pipeline() as pipe:
        pipe.delete(name)
        pipe.zrem(DUE, name)
        pipe.execute()


def active(store, token, endpoint):
    name = record_key(token)
    raw = store.get(name)
    if not raw:
        return False
    record = json.loads(raw)
    return store.get(record["owner"]) == name and decrypt_secret(record["target"]) == endpoint


def check_one(store, name):
    # The sorted set is a lease across API replicas. Expired records are pruned.
    now = time.time()
    claimed = store.eval("""
        local due = redis.call('ZSCORE', KEYS[1], ARGV[1])
        if not due or tonumber(due) > tonumber(ARGV[2]) then return 0 end
        redis.call('ZADD', KEYS[1], ARGV[3], ARGV[1])
        return 1
    """, 1, DUE, name, now, now + 180)
    if not claimed:
        return
    with store.pipeline() as pipe:
        pipe.watch(name)
        raw = pipe.get(name)
        record = json.loads(raw) if raw else None
        session = pipe.get(record["session"]) if record else None
        if not session or pipe.get(record["owner"]) != name:
            pipe.multi()
            pipe.delete(name)
            pipe.zrem(DUE, name)
            pipe.execute()
            return
        credentials = json.loads(session)
        current = inbox(credentials["address"], decrypt_secret(credentials["password"]), record["last"])
        if arrived(record["last"], current):
            if pipe.get(name) != raw or not pipe.exists(record["session"]) or pipe.get(record["owner"]) != name:
                return
            status = send(store, decrypt_secret(record["target"]))
            if status in (404, 410):
                pipe.multi()
                pipe.delete(name)
                pipe.zrem(DUE, name)
                pipe.execute()
                return
            if not 200 <= status < 300:
                return
        record["last"] = current
        pipe.multi()
        pipe.set(name, json.dumps(record), xx=True, keepttl=True)
        pipe.zadd(DUE, {name: time.time() + INTERVAL}, xx=True)
        pipe.execute()


def tick():
    with _redis() as store:
        for name in store.zrangebyscore(DUE, 0, time.time(), start=0, num=10):
            try:
                check_one(store, name)
            except WatchError:
                continue
            except Exception:
                logger.warning("iMail push check postponed")


async def worker():
    while True:
        await asyncio.sleep(5)
        try:
            await asyncio.to_thread(tick)
        except Exception:
            logger.warning("iMail push queue unavailable")


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(worker())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
