from unittest.mock import Mock

import pytest
from redis.exceptions import ConnectionError

from app.services.webmail_draft_lock import draft_replacement_lock, DraftLockUnavailable


def test_lock_contention():
    redis = Mock()
    redis.lock.return_value.acquire.return_value = False
    with pytest.raises(DraftLockUnavailable):
        with draft_replacement_lock(redis, "a@example.com", 42, 17):
            pytest.fail("Contended lock entered")
    redis.lock.return_value.release.assert_not_called()


def test_lock_release_on_error():
    redis = Mock()
    redis.lock.return_value.acquire.return_value = True
    with pytest.raises(ValueError):
        with draft_replacement_lock(redis, "a@example.com", 42, 17):
            raise ValueError("operation failed")
    redis.lock.return_value.release.assert_called_once()


def test_redis_unavailable():
    redis = Mock()
    redis.lock.return_value.acquire.side_effect = ConnectionError("offline")
    with pytest.raises(DraftLockUnavailable):
        with draft_replacement_lock(redis, "a@example.com", 42, 17):
            pytest.fail("Unavailable lock entered")


def test_mailbox_and_revision_isolation():
    redis = Mock()
    redis.lock.return_value.acquire.return_value = True
    for address, generation, uid in [
        ("A@example.com", 42, 17), ("a@example.com", 42, 17),
        ("b@example.com", 42, 17), ("a@example.com", 43, 17),
        ("a@example.com", 42, 18),
    ]:
        with draft_replacement_lock(redis, address, generation, uid):
            pass
    keys = [call.args[0] for call in redis.lock.call_args_list]
    assert keys[0] == keys[1]
    assert len(set(keys)) == 4


def test_real_redis_contention():
    import os
    from uuid import uuid4
    from redis import Redis

    url = os.environ.get("DRAFT_TEST_REDIS_URL")
    if not url:
        pytest.skip("Dedicated Redis integration endpoint not configured")
    first = Redis.from_url(url)
    second = Redis.from_url(url)
    address = f"{uuid4().hex}@example.com"
    try:
        with draft_replacement_lock(first, address, 42, 17):
            with pytest.raises(DraftLockUnavailable):
                with draft_replacement_lock(second, address, 42, 17):
                    pytest.fail("Concurrent client acquired the same draft")
            with draft_replacement_lock(second, address, 42, 18):
                pass
        with draft_replacement_lock(second, address, 42, 17):
            pass
    finally:
        first.close()
        second.close()
