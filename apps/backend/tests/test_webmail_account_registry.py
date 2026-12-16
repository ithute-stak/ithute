import json
import secrets
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.core.security import encrypt_secret
from app.services import webmail_account_registry as registry
from app.services.webmail import WebmailError, _redis, _session_key


@pytest.fixture
def accounts():
    store = _redis()
    keys = []
    def browser():
        token = registry.create_registry()
        keys.append(registry._key(token))
        return token
    def session(address):
        token = secrets.token_urlsafe(48)
        key = _session_key(token)
        keys.extend([key, registry._owner_key(token)])
        store.setex(key, 300, json.dumps({
            "address": address, "password": encrypt_secret("test-only-password"),
        }))
        return token
    yield store, browser, session
    if keys:
        store.delete(*keys)


def test_cross_registry_access_and_revocation(accounts):
    store, browser, session = accounts
    a, b = browser(), browser()
    token = session("a@example.test")
    account = registry.register_authenticated_session(a, token)
    with pytest.raises(WebmailError):
        registry.resolve_account(b, account)
    with pytest.raises(WebmailError):
        registry.register_authenticated_session(b, token)
    assert not registry.revoke_account(b, account)
    assert registry.resolve_account(a, account)[0] == "a@example.test"
    assert registry.list_accounts(a) == [{"id": account, "address": "a@example.test"}]


def test_individual_and_all_revocation(accounts):
    store, browser, session = accounts
    a = browser()
    first, second = session("a@example.test"), session("b@example.test")
    one = registry.register_authenticated_session(a, first)
    two = registry.register_authenticated_session(a, second)
    assert registry.revoke_account(a, one)
    assert not store.exists(_session_key(first))
    assert registry.resolve_account(a, two)[0] == "b@example.test"
    assert registry.revoke_registry(a) == 1
    assert not store.exists(_session_key(second))
    with pytest.raises(WebmailError):
        registry.resolve_account(a, two)


def test_expired_session_rejected(accounts):
    store, browser, session = accounts
    a = browser()
    token = session("a@example.test")
    account = registry.register_authenticated_session(a, token)
    store.delete(_session_key(token))
    with pytest.raises(WebmailError):
        registry.resolve_account(a, account)


def test_concurrent_registration_limit(accounts):
    store, browser, session = accounts
    a = browser()
    tokens = [session(f"user{i}@example.test") for i in range(8)]
    def register(token):
        try:
            return registry.register_authenticated_session(a, token)
        except WebmailError:
            return None
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(register, tokens))
    assert sum(result is not None for result in results) == registry.MAX_ACCOUNTS
    assert len(registry.list_accounts(a)) == registry.MAX_ACCOUNTS


def test_registry_expiry_rejects_access(accounts):
    store, browser, session = accounts
    a = browser()
    account = registry.register_authenticated_session(a, session("a@example.test"))
    store.delete(registry._key(a))
    with pytest.raises(WebmailError):
        registry.resolve_account(a, account)
