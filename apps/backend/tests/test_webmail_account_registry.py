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


def test_http_mailbox_scope(accounts, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.v1 import webmail

    _, browser, session = accounts
    a, b = browser(), browser()
    first = registry.register_authenticated_session(a, session("a@example.test"))
    second = registry.register_authenticated_session(a, session("b@example.test"))
    foreign = registry.register_authenticated_session(b, session("c@example.test"))
    legacy = session("legacy@example.test")
    calls = []

    def fake_messages(address, password, **kwargs):
        calls.append(address)
        return {"items": [{"uid": "42", "subject": address}], "total": 1}

    monkeypatch.setattr(webmail, "messages", fake_messages)
    app = FastAPI()
    app.include_router(webmail.router)
    with TestClient(app) as client:
        client.cookies.set(webmail.settings.webmail_session_cookie_name, legacy)
        assert client.get("/webmail/messages").json()["items"][0]["subject"] == "legacy@example.test"
        client.cookies.set(webmail.ACCOUNT_COOKIE, a)
        headers = {"x-imail-account-request": "1"}
        for account, address in [(first, "a@example.test"), (second, "b@example.test")]:
            response = client.get("/webmail/messages", headers={**headers, "x-imail-account-id": account})
            assert response.status_code == 200
            assert response.json()["items"] == [{"uid": "42", "subject": address}]
        before = len(calls)
        for account in [foreign, "invalid", ""]:
            assert client.get("/webmail/messages", headers={**headers, "x-imail-account-id": account}).status_code == 401
        assert client.get("/webmail/messages", headers=headers).status_code == 401
        assert client.get("/webmail/messages", headers={"x-imail-account-id": first}).status_code == 403
        registry.revoke_account(a, first)
        assert client.get("/webmail/messages", headers={**headers, "x-imail-account-id": first}).status_code == 401
        assert len(calls) == before
