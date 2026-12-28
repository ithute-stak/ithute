"""Serialize iMail replacement requests for the same draft revision."""

from contextlib import contextmanager
from hashlib import sha256

from redis.exceptions import RedisError, LockError


class DraftLockUnavailable(RuntimeError):
    pass


@contextmanager
def draft_replacement_lock(redis_client, address: str, uidvalidity: int, uid: int):
    owner = sha256(address.strip().lower().encode()).hexdigest()
    key = f"webmail:draft-lock:{owner}:{uidvalidity}:{uid}"
    lock = redis_client.lock(key, timeout=300, blocking_timeout=0)
    try:
        acquired = lock.acquire(blocking=False)
    except RedisError as exc:
        raise DraftLockUnavailable("Draft lock unavailable") from exc
    if not acquired:
        raise DraftLockUnavailable("Draft is being edited by another session")
    try:
        yield lock
    finally:
        try:
            lock.release()
        except (LockError, RedisError):
            # Redis lock release compares the ownership token; never delete a
            # successor's lock. Expiry bounds recovery after a worker crash.
            pass
