"""Bind the Redis push lease to a live Phase 21 principal."""

from contextlib import nullcontext

from ..notifications.push import PushService
from ..standalone.runtime import close, digest


def build(sessions, store, transport, encrypt, decrypt):
    def authorized(key, address):
        prefix = "webmail:session:"
        if not key.startswith(prefix):
            return False
        stamp = store.get("imail:principal:" + key[len(prefix) :])
        owner = sessions.identities.active(address)
        return bool(owner and stamp == owner.stamp())

    return PushService(
        encrypt=encrypt,
        decrypt=decrypt,
        hash_token=digest,
        imap=transport,
        close_imap=close,
        session_key=sessions.hosted._session_key,
        redis=lambda: nullcontext(store),
        authorized=authorized,
    )
