"""Session-bound, payload-free Web Push for the hosted mobile inbox."""

import asyncio
import base64
import json
import logging
import re
import time
from contextlib import asynccontextmanager, suppress

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException
from redis.exceptions import WatchError

logger = logging.getLogger("app.services.imail_push")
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
            if endpoint.startswith(prefix) and re.fullmatch(
                r"[a-zA-Z0-9_:=.~-]{16,2048}", endpoint[len(prefix) :]
            ):
                return base
    raise ValueError("Unsupported browser push service")


def public_key(key):
    data = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def arrived(old, new):
    return old[0] == new[0] and new[1] > old[1] and new[2] > 0


class PushService:
    """Session-bound subscription and delivery with host-supplied infrastructure."""

    queue_key = DUE
    signer_key = SIGNER

    def __init__(
        self,
        *,
        encrypt,
        decrypt,
        hash_token,
        imap,
        close_imap,
        session_key,
        redis,
        probe=None,
        authorized=None,
    ):
        self.authorized = authorized
        self.encrypt_secret = encrypt
        self.decrypt_secret = decrypt
        self.hash_token = hash_token
        self._imap = imap
        self._close_imap = close_imap
        self._session_key = session_key
        self._redis = redis
        self.probe = probe if probe is not None else self.inbox

    def signing_key(self, store):
        raw = store.get(self.signer_key)
        if not raw:
            key = ec.generate_private_key(ec.SECP256R1())
            pem = key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ).decode()
            store.set(self.signer_key, self.encrypt_secret(pem), nx=True)
            raw = store.get(self.signer_key)
        return serialization.load_pem_private_key(
            self.decrypt_secret(raw).encode(), password=None
        )

    def send(self, store, endpoint):
        audience = origin(endpoint)
        key = self.signing_key(store)
        token = jwt.encode(
            {
                "aud": audience,
                "exp": int(time.time()) + 600,
                "sub": "mailto:info@ithute.co.ls",
            },
            key,
            algorithm="ES256",
        )
        # Empty push wakes the worker. No mailbox data is sent to the provider.
        response = httpx.post(
            endpoint,
            content=b"",
            timeout=8,
            follow_redirects=False,
            headers={
                "TTL": "60",
                "Authorization": f"vapid t={token}, k={public_key(key)}",
            },
        )
        return response.status_code

    def inbox(self, address, password, previous=None):
        client = self._imap(address, password)
        try:
            status, rows = client.status("INBOX", "(UIDVALIDITY UIDNEXT UNSEEN)")
            if status != "OK" or not rows or not rows[0]:
                raise RuntimeError("Inbox status unavailable")
            fields = dict(
                re.findall(rb"(UIDVALIDITY|UIDNEXT|UNSEEN)\s+(\d+)", rows[0].upper())
            )
            current = [int(fields[k]) for k in (b"UIDVALIDITY", b"UIDNEXT", b"UNSEEN")]
            if previous and arrived(previous, current):
                selected, _ = client.select("INBOX", readonly=True)
                if selected != "OK":
                    raise RuntimeError("Inbox unavailable")
                result, found = client.uid(
                    "search", None, "UNSEEN", "UID", f"{previous[1]}:{current[1] - 1}"
                )
                if result != "OK":
                    raise RuntimeError("Unread check unavailable")
                if not found or not found[0]:
                    current[2] = 0
            return current
        finally:
            self._close_imap(client)

    def record_key(self, token):
        return "imail:push:subscription:" + self.hash_token(token)

    def register(self, store, token, endpoint, credentials):
        origin(endpoint)
        baseline = self.probe(*credentials)
        session = self._session_key(token)
        ttl = store.ttl(session)
        if ttl <= 0:
            raise ValueError("Session expired")
        name = self.record_key(token)
        owner = "imail:push:owner:" + self.hash_token(endpoint)
        value = json.dumps(
            {
                "session": session,
                "owner": owner,
                "target": self.encrypt_secret(endpoint),
                "last": baseline,
            }
        )
        with store.pipeline() as pipe:
            pipe.set(name, value, ex=ttl)
            pipe.set(owner, name, ex=ttl)
            pipe.zadd(self.queue_key, {name: time.time() + INTERVAL})
            pipe.execute()

    def revoke(self, store, token):
        name = self.record_key(token)
        with store.pipeline() as pipe:
            pipe.delete(name)
            pipe.zrem(self.queue_key, name)
            pipe.execute()

    def active(self, store, token, endpoint):
        name = self.record_key(token)
        raw = store.get(name)
        if not raw:
            return False
        record = json.loads(raw)
        return (
            store.get(record["owner"]) == name
            and self.decrypt_secret(record["target"]) == endpoint
        )

    def check_one(self, store, name):
        # The sorted set is a lease across API replicas. Expired records are pruned.
        now = time.time()
        claimed = store.eval(
            """
            local due = redis.call('ZSCORE', KEYS[1], ARGV[1])
            if not due or tonumber(due) > tonumber(ARGV[2]) then return 0 end
            redis.call('ZADD', KEYS[1], ARGV[3], ARGV[1])
            return 1
        """,
            1,
            self.queue_key,
            name,
            now,
            now + 180,
        )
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
                pipe.zrem(self.queue_key, name)
                pipe.execute()
                return
            credentials = json.loads(session)

            def permitted():
                return self.authorized is None or self.authorized(
                    record["session"], credentials["address"]
                )

            if not permitted():
                pipe.multi()
                pipe.delete(name)
                pipe.zrem(self.queue_key, name)
                pipe.execute()
                return
            current = self.probe(
                credentials["address"],
                self.decrypt_secret(credentials["password"]),
                record["last"],
            )
            if arrived(record["last"], current):
                if (
                    pipe.get(name) != raw
                    or pipe.get(record["session"]) != session
                    or not permitted()
                    or pipe.get(record["owner"]) != name
                ):
                    return
                status = self.send(store, self.decrypt_secret(record["target"]))
                if status in (404, 410):
                    pipe.multi()
                    pipe.delete(name)
                    pipe.zrem(self.queue_key, name)
                    pipe.execute()
                    return
                if not 200 <= status < 300:
                    return
            record["last"] = current
            pipe.multi()
            pipe.set(name, json.dumps(record), xx=True, keepttl=True)
            pipe.zadd(self.queue_key, {name: time.time() + INTERVAL}, xx=True)
            pipe.execute()

    def tick(self):
        with self._redis() as store:
            for name in store.zrangebyscore(
                self.queue_key, 0, time.time(), start=0, num=10
            ):
                try:
                    self.check_one(store, name)
                except WatchError:
                    continue
                except Exception:  # noqa: BLE001 - keep polling after transient failures
                    logger.warning("iMail push check postponed")

    async def worker(self):
        while True:
            await asyncio.sleep(5)
            try:
                await asyncio.to_thread(self.tick)
            except Exception:  # noqa: BLE001 - keep polling after transient failures
                logger.warning("iMail push queue unavailable")

    @asynccontextmanager
    async def lifespan(self, app):
        task = asyncio.create_task(self.worker())
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    def browser_push(self, request, payload, token, credentials_for):
        if (
            request.headers.get("x-imail-push") != "1"
            or "x-imail-account-id" in request.headers
            or "x-imail-account-request" in request.headers
        ):
            raise HTTPException(status_code=403, detail="Primary mailbox required")
        credentials = credentials_for(token)
        if payload.action != "status" and payload.address != credentials[0]:
            raise HTTPException(status_code=409, detail="Mailbox changed")
        try:
            with self._redis() as store:
                if payload.action == "disable":
                    self.revoke(store, token)
                    return {"enabled": False}
                if payload.action == "enable":
                    self.register(store, token, payload.endpoint, credentials)
                return {
                    "enabled": self.active(store, token, payload.endpoint),
                    "public_key": public_key(self.signing_key(store)),
                    "address": credentials[0],
                }
        except ValueError as exc:
            raise HTTPException(
                status_code=422, detail="Check browser support and session"
            ) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=503, detail="Browser push unavailable"
            ) from exc
