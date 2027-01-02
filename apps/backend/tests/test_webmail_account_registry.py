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
        store.set(key, json.dumps({
            "address": address, "password": encrypt_secret("test-only-password"),
        }), ex=300)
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

    monkeypatch.setattr(webmail, "folders", lambda address, password: [{"name": address}])
    monkeypatch.setattr(webmail, "messages", fake_messages)
    app = FastAPI()
    app.include_router(webmail.router)
    with TestClient(app) as client:
        client.cookies.set(webmail.settings.webmail_session_cookie_name, legacy)
        assert client.get("/webmail/messages").json()["items"][0]["subject"] == "legacy@example.test"
        client.cookies.set(webmail.ACCOUNT_COOKIE, a)
        headers = {"x-imail-account-request": "1"}
        for account, address in [(first, "a@example.test"), (second, "b@example.test")]:
            assert client.get("/webmail/folders", headers={**headers, "x-imail-account-id": account}).json() == {"items": [{"name": address}]}
            response = client.get("/webmail/messages", headers={**headers, "x-imail-account-id": account})
            assert response.status_code == 200
            assert response.json()["items"] == [{"uid": "42", "subject": address}]
        before = len(calls)
        assert client.get("/webmail/folders").json()["items"] == [{"name": "legacy@example.test"}]
        for account in [foreign, "invalid", ""]:
            assert client.get("/webmail/folders", headers={**headers, "x-imail-account-id": account}).status_code == 401
            assert client.get("/webmail/messages", headers={**headers, "x-imail-account-id": account}).status_code == 401
        assert client.get("/webmail/messages", headers=headers).status_code == 401
        assert client.get("/webmail/messages", headers={"x-imail-account-id": first}).status_code == 403
        registry.revoke_account(a, first)
        assert client.get("/webmail/messages", headers={**headers, "x-imail-account-id": first}).status_code == 401
        assert len(calls) == before


def test_http_mutations_and_attachments_are_account_scoped(accounts, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.v1 import webmail

    _, browser, session = accounts
    a, b = browser(), browser()
    first = registry.register_authenticated_session(a, session("a@example.test"))
    second = registry.register_authenticated_session(a, session("b@example.test"))
    foreign = registry.register_authenticated_session(b, session("c@example.test"))
    calls = []

    def mutation(operation):
        def execute(address, password, uid, folder, *args):
            calls.append((operation, address, uid, folder))
            return {"ok": True}
        return execute

    def attachment(address, password, uid, folder, index):
        calls.append(("attachment", address, uid, folder))
        return "example.txt", "text/plain", address.encode()

    monkeypatch.setattr(webmail, "set_flags", mutation("flags"))
    monkeypatch.setattr(webmail, "move_message", mutation("move"))
    monkeypatch.setattr(webmail, "delete_message", mutation("delete"))
    monkeypatch.setattr(webmail, "attachment", attachment)
    app = FastAPI()
    app.include_router(webmail.router)
    operations = [
        ("PATCH", "/webmail/messages/42/flags", {"json": {"seen": True}}, "flags"),
        ("POST", "/webmail/messages/42/move", {"json": {"destination": "Archive"}}, "move"),
        ("DELETE", "/webmail/messages/42", {}, "delete"),
        ("GET", "/webmail/messages/42/attachments/0", {}, "attachment"),
    ]
    with TestClient(app) as client:
        client.cookies.set(webmail.ACCOUNT_COOKIE, a)
        for account, address in [(first, "a@example.test"), (second, "b@example.test")]:
            headers = {"x-imail-account-request": "1", "x-imail-account-id": account}
            for method, path, kwargs, operation in operations:
                response = client.request(method, path, headers=headers, **kwargs)
                assert response.status_code == 200
                assert calls[-1] == (operation, address, "42", "INBOX")
                if operation == "attachment":
                    assert response.content == address.encode()
                    assert "no-store" in response.headers["cache-control"]
        before = len(calls)
        for selector in [foreign, "invalid", first]:
            if selector == first:
                registry.revoke_account(a, first)
            for method, path, kwargs, _ in operations:
                response = client.request(method, path, headers={
                    "x-imail-account-request": "1", "x-imail-account-id": selector,
                }, **kwargs)
                assert response.status_code == 401
        assert len(calls) == before


def test_http_outgoing_mail_is_account_scoped(accounts, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.v1 import webmail
    from types import SimpleNamespace

    _, browser, session = accounts
    a, b = browser(), browser()
    first = registry.register_authenticated_session(a, session("a@example.test"))
    second = registry.register_authenticated_session(a, session("b@example.test"))
    foreign = registry.register_authenticated_session(b, session("c@example.test"))
    calls = []
    prepared = []

    def prepare(db, *, sender_address, **kwargs):
        prepared.append(sender_address)
        return None, SimpleNamespace(public_dict=lambda: {})

    def send(kind):
        def execute(address, password, *args):
            calls.append((kind, address))
            return {"ok": True}
        return execute

    monkeypatch.setattr(webmail, "prepare_first_contact", prepare)
    monkeypatch.setattr(webmail, "decorate_first_contact_text", lambda body, context: body)
    monkeypatch.setattr(webmail, "decorate_first_contact_html", lambda body, context: body)
    monkeypatch.setattr(webmail, "record_successful_send", lambda *args, **kwargs: None)
    monkeypatch.setattr(webmail, "send_message", send("plain"))
    monkeypatch.setattr(webmail, "send_rich_message", send("rich"))
    app = FastAPI()
    app.include_router(webmail.router)
    app.dependency_overrides[webmail.get_db] = lambda: None
    payload = {"to": ["recipient@example.com"], "subject": "Test", "body_text": "Test",
               "in_reply_to": "<original@example.com>", "references": "<original@example.com>"}
    with TestClient(app) as client:
        client.cookies.set(webmail.ACCOUNT_COOKIE, a)
        for account, address in [(first, "a@example.test"), (second, "b@example.test")]:
            headers = {"x-imail-account-request": "1", "x-imail-account-id": account}
            for path, kind in [("/webmail/send", "plain"), ("/webmail/send-rich", "rich")]:
                response = client.post(path, headers=headers, json=payload)
                assert response.status_code == 202, response.text
                assert calls[-1] == (kind, address)
                assert prepared[-1] == address
        before = len(calls)
        registry.revoke_account(a, first)
        for selector in [foreign, "invalid", first, ""]:
            for path in ["/webmail/send", "/webmail/send-rich"]:
                response = client.post(path, headers={
                    "x-imail-account-request": "1", "x-imail-account-id": selector,
                }, json=payload)
                assert response.status_code == 401
        assert len(calls) == len(prepared) == before


def test_expired_account_slot_recovery(accounts):
    store, browser, session = accounts
    a = browser()
    tokens = [session(f"user{i}@example.test") for i in range(registry.MAX_ACCOUNTS)]
    ids = [registry.register_authenticated_session(a, token) for token in tokens]
    store.delete(_session_key(tokens[0]))
    replacement = session("user0@example.test")
    new_id = registry.register_authenticated_session(a, replacement)
    assert new_id != ids[0]
    assert len(registry.list_accounts(a)) == registry.MAX_ACCOUNTS
    assert registry.resolve_account(a, new_id)[0] == "user0@example.test"
    with pytest.raises(WebmailError):
        registry.resolve_account(a, ids[0])


def test_listing_prunes_expired_accounts(accounts):
    store, browser, session = accounts
    a = browser()
    token = session("a@example.test")
    registry.register_authenticated_session(a, token)
    store.delete(_session_key(token))
    assert registry.list_accounts(a) == []
    assert not store.exists(registry._owner_key(token))
    assert store.pttl(registry._key(a)) > 0


def test_session_lifetime_capped_by_registry(accounts):
    store, browser, session = accounts
    a = browser()
    store.pexpire(registry._key(a), 60000)
    token = session("a@example.test")
    registry.register_authenticated_session(a, token)
    registry_ttl = store.pttl(registry._key(a))
    session_ttl = store.pttl(_session_key(token))
    owner_ttl = store.pttl(registry._owner_key(token))
    assert 0 < session_ttl <= registry_ttl + 100
    assert 0 < owner_ttl <= registry_ttl + 100
    assert registry_ttl <= 60000


def test_public_account_management(accounts, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.v1 import webmail

    store, browser, session = accounts
    created = []
    original_create = registry.create_registry

    def create():
        value = original_create()
        created.append(value)
        return value

    monkeypatch.setattr(registry, "create_registry", create)
    monkeypatch.setattr(webmail, "_authenticate_mailbox",
                        lambda payload, request, db: session(payload.address))
    app = FastAPI()
    app.include_router(webmail.router, prefix="/api/v1")
    app.dependency_overrides[webmail.get_db] = lambda: None
    headers = {"x-imail-account-request": "1"}
    try:
        with TestClient(app, base_url="https://testserver") as client:
            path = "/api/v1/webmail/accounts"
            payload = {"address": "a@example.com", "password": "test-password"}
            assert client.post(path, json=payload).status_code == 403
            first = client.post(path, headers=headers, json=payload)
            assert first.status_code == 201, first.text
            assert "httponly" in first.headers["set-cookie"].lower()
            assert "samesite=strict" in first.headers["set-cookie"].lower()
            one = first.json()
            second = client.post(path, headers=headers, json={**payload, "address": "b@example.com"})
            assert second.status_code == 201, second.text
            two = second.json()
            assert {item["id"] for item in client.get(path, headers=headers).json()["items"]} == {one["id"], two["id"]}
            for item in [one, two]:
                response = client.get("/api/v1/webmail/session", headers={
                    **headers, "x-imail-account-id": item["id"],
                })
                assert response.status_code == 200
                assert response.json()["address"] == item["address"]
            assert client.delete(path + "/" + one["id"], headers=headers).status_code == 200
            assert client.get(path, headers=headers).json()["items"] == [two]
            assert client.delete(path, headers=headers).status_code == 200
            assert client.get(path, headers=headers).status_code == 401
            # A primary sign-out also ends additional mailbox sessions.
            extra = client.post(path, headers=headers, json=payload).json()
            previous = created[-1]
            assert client.delete("/api/v1/webmail/session").status_code == 204
            assert webmail.ACCOUNT_COOKIE not in client.cookies
            with pytest.raises(WebmailError):
                registry.resolve_account(previous, extra["id"])
            # New primary logins never inherit a prior browser registry.
            assert client.post(path, headers=headers, json=payload).status_code == 201
            assert client.post("/api/v1/webmail/session", json=payload).is_success
            assert webmail.ACCOUNT_COOKIE not in client.cookies
    finally:
        for value in created:
            registry.revoke_registry(value)


def test_contact_search_is_account_scoped(accounts, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.v1 import webmail

    _, browser, session = accounts
    a, b = browser(), browser()
    first = registry.register_authenticated_session(a, session("a@example.test"))
    second = registry.register_authenticated_session(a, session("b@example.test"))
    foreign = registry.register_authenticated_session(b, session("c@example.test"))
    calls = []

    def contacts(address, query):
        calls.append((address, query))
        return [{"email": address, "name": query}]

    monkeypatch.setattr(webmail, "contacts", contacts)
    app = FastAPI()
    app.include_router(webmail.router)
    with TestClient(app) as client:
        client.cookies.set(webmail.ACCOUNT_COOKIE, a)
        for selector, address in [(first, "a@example.test"), (second, "b@example.test")]:
            response = client.get("/webmail/contacts", params={"q": "ithute"}, headers={
                "x-imail-account-request": "1", "x-imail-account-id": selector,
            })
            assert response.status_code == 200
            assert response.json()["items"] == [{"email": address, "name": "ithute"}]
            assert calls[-1] == (address, "ithute")
        before = len(calls)
        registry.revoke_account(a, first)
        for selector in [foreign, first, "invalid", ""]:
            response = client.get("/webmail/contacts", headers={
                "x-imail-account-request": "1", "x-imail-account-id": selector,
            })
            assert response.status_code == 401
        assert client.get("/webmail/contacts", headers={
            "x-imail-account-id": second,
        }).status_code == 403
        assert len(calls) == before


def test_background_alert_lifecycle(accounts, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.v1 import webmail
    from app.services import imail_push as push

    store, _, session = accounts
    token = session("alerts@example.test")
    name = push.record_key(token)
    monkeypatch.setattr(push, "DUE", name + ":queue")
    monkeypatch.setattr(push, "SIGNER", name + ":signing")
    endpoint = "https://fcm.googleapis.com/fcm/send/" + secrets.token_urlsafe(32)
    owner = "imail:push:owner:" + push.hash_token(endpoint)
    state = [8, 101, 5]
    deliveries = []
    result = 201

    def simulate(url, **kwargs):
        assert url == endpoint and kwargs["content"] == b""
        assert not kwargs["follow_redirects"]
        assert kwargs["headers"]["Authorization"].startswith("vapid t=")
        deliveries.append(url)
        return type("Reply", (), {"status_code": result})()

    monkeypatch.setattr(push.httpx, "post", simulate)
    monkeypatch.setattr(push, "inbox", lambda address, password, previous=None: state)
    app = FastAPI()
    app.include_router(webmail.router)
    headers = {"x-imail-push": "1"}
    path = "/webmail/browser-push"
    payload = {"action": "enable", "endpoint": endpoint, "address": "alerts@example.test"}

    def run():
        store.zadd(push.DUE, {name: 0})
        push.check_one(store, name)

    try:
        with TestClient(app, base_url="https://testserver") as client:
            assert client.post(path, headers=headers, json=payload).status_code == 401
            client.cookies.set(webmail.settings.webmail_session_cookie_name, token)
            assert client.post(path, json=payload).status_code == 403
            assert client.post(path, headers={**headers, "x-imail-account-id": "other"}, json=payload).status_code == 403
            assert client.post(path, headers=headers, json={**payload, "address": "other@example.test"}).status_code == 409
            assert client.post(path, headers=headers, json=payload).json()["enabled"]
            assert endpoint not in store.get(name) and token not in store.get(name)
            run()
            state[2] += 1
            run()
            assert not deliveries
            state[1] += 1
            run()
            run()
            assert deliveries == [endpoint]
            state[0] += 1
            state[1] += 1
            run()
            assert deliveries == [endpoint]
            result = 410
            state[1] += 1
            run()
            assert not store.exists(name)
            assert client.post(path, headers=headers, json=payload).json()["enabled"]
            assert not client.post(path, headers=headers, json={**payload, "action": "disable"}).json()["enabled"]
            assert not store.exists(name)
            assert client.post(path, headers=headers, json=payload).json()["enabled"]
            store.delete(_session_key(token))
            state[1] += 1
            run()
            assert not store.exists(name)
            assert len(deliveries) == 2
    finally:
        store.delete(name, push.DUE, push.SIGNER, owner)


def test_background_push_provider_restrictions():
    from app.services.imail_push import origin

    for endpoint in ["http://fcm.googleapis.com/fcm/send/" + "x" * 32,
                     "https://example.com/wp/" + "x" * 32,
                     "https://web.push.apple.com/invalid/path"]:
        with pytest.raises(ValueError):
            origin(endpoint)


@pytest.mark.parametrize("found, expected", [(b"", False), (b"105", True)])
def test_push_checks_only_unseen_new_uids_without_reading_bodies(monkeypatch, found, expected):
    from app.services import imail_push as push

    calls = []

    class Inbox:
        def status(self, folder, fields):
            assert folder == "INBOX"
            return "OK", [b"INBOX (UNSEEN 4 UIDNEXT 107 UIDVALIDITY 8)"]

        def select(self, folder, readonly=False):
            assert folder == "INBOX" and readonly
            return "OK", [b"18"]

        def uid(self, *args):
            calls.append(args)
            return "OK", [found]

        def logout(self):
            calls.append("closed")

    monkeypatch.setattr(push, "_imap", lambda address, password: Inbox())
    previous = [8, 104, 3]
    current = push.inbox("primary@example.test", "test-only", previous)
    assert push.arrived(previous, current) is expected
    assert calls == [("search", None, "UNSEEN", "UID", "104:106"), "closed"]


def test_theme_sync_across_sessions_and_scoped_mailboxes(accounts, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.v1 import external_webmail_preferences as external, webmail

    store, browser, session = accounts
    app = FastAPI()
    app.include_router(webmail.router)
    app.include_router(external.router)
    address = f"{secrets.token_hex(8)}@example.test"
    other = f"other-{address}"
    registry_token = browser()
    selector = registry.register_authenticated_session(registry_token, session(other))
    headers = {"x-imail-account-request": "1", "x-imail-account-id": selector}
    url = "/webmail/appearance"
    change = {"address": address, "theme": "system"}
    try:
        with TestClient(app) as pc, TestClient(app) as phone:
            assert pc.get(url).status_code == 401
            assert phone.put(url, json=change).status_code == 401
            for device in (pc, phone):
                device.cookies.set(webmail.settings.webmail_session_cookie_name, session(address))
            assert phone.get(url).json()["theme"] is None
            assert pc.put(url, json={**change, "theme": "invalid"}).status_code == 422
            assert pc.put(url, json=change).json() == change
            result = phone.get(url)
            assert result.json() == change
            assert "no-store" in result.headers["cache-control"]
            dark = {**change, "theme": "dark"}
            assert phone.put(url, json={**dark, "initialize": True}).json() == change
            assert phone.put(url, json=dark).json() == dark
            assert pc.get(url).json() == dark
            pc.cookies.set(webmail.ACCOUNT_COOKIE, registry_token)
            assert pc.put(url, headers=headers, json=change).status_code == 409
            assert pc.get(url, headers=headers).json() == {"address": other, "theme": None}
            initial = {**change, "address": other}
            assert pc.put(url, headers=headers, json={**initial, "initialize": True}).json() == initial
            assert pc.get(url, headers=headers).json() == initial
            assert phone.get(url).json() == dark
            monkeypatch.setattr(external, "_address", lambda token: address)
            assert pc.get("/webmail/external/appearance").json()["theme"] is None
    finally:
        store.delete(*(f"webmail:appearance:v1:hosted:{email}" for email in (address, other)))


def test_sidebar_restored_after_login_with_mailbox_isolation(accounts, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.v1 import external_webmail_preferences as external, webmail

    store, browser, session = accounts
    app = FastAPI()
    app.include_router(webmail.router)
    app.include_router(external.router)
    address = f"{secrets.token_hex(8)}@example.test"
    other = f"other-{address}"
    url = "/webmail/appearance/sidebar"
    ext = "/webmail/external/appearance/sidebar"
    cookie = webmail.settings.webmail_session_cookie_name
    compact = {"address": address, "collapsed": True}
    try:
        with TestClient(app) as client:
            assert client.get(url).status_code == 401
            assert client.put(url, json=compact).status_code == 401
            client.cookies.set(cookie, session(address))
            assert client.get(url).json()["collapsed"] is None
            assert client.put(url, json={**compact, "collapsed": "false"}).status_code == 422
            assert client.put(url, json=compact).json() == compact
            assert client.put("/webmail/appearance", json={"address": address, "theme": "dark"}).is_success
            client.cookies.clear()
            assert client.get(url).status_code == 401
            client.cookies.set(cookie, session(address))
            restored = client.get(url)
            assert restored.json() == compact
            assert "no-store" in restored.headers["cache-control"]
            token = browser()
            selector = registry.register_authenticated_session(token, session(other))
            client.cookies.set(webmail.ACCOUNT_COOKIE, token)
            headers = {"x-imail-account-id": selector, "x-imail-account-request": "1"}
            assert client.get(url, headers=headers).json() == {"address": other, "collapsed": None}
            assert client.put(url, headers=headers, json=compact).status_code == 409
            second = {"address": other, "collapsed": False}
            assert client.put(url, headers=headers, json=second).json() == second
            assert client.get(url, headers=headers).json() == second
            monkeypatch.setattr(external, "_address", lambda token: address)
            assert client.get(ext).json()["collapsed"] is None
            expanded = {**compact, "collapsed": False}
            assert client.put(ext, json=expanded).json() == expanded
            assert client.get(ext).json() == expanded
            assert client.get(url).json() == compact
            assert client.put(url, json=expanded).is_success
            client.cookies.set(cookie, session(address))
            assert client.get(url).json() == expanded
            assert client.get("/webmail/appearance").json()["theme"] == "dark"
    finally:
        store.delete(f"webmail:sidebar:v1:hosted:{address}", f"webmail:sidebar:v1:hosted:{other}",
                     f"webmail:sidebar:v1:external:{address}", f"webmail:appearance:v1:hosted:{address}")


def test_live_counts_use_selected_mailbox_and_skip_contact_discovery(accounts, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.v1 import webmail
    from app.services import webmail_polish

    _, browser, session = accounts
    app = FastAPI()
    app.include_router(webmail.router)
    token = browser()
    selector = registry.register_authenticated_session(token, session("secondary@example.test"))
    headers = {"x-imail-account-id": selector, "x-imail-account-request": "1"}
    scans = []
    monkeypatch.setattr(webmail_polish, "_scan_contact_folder", lambda *args: scans.append(True))

    class Mailbox:
        def __init__(self, address):
            self.address = address

        def list(self):
            return "OK", [b'() "/" "INBOX"']

        def status(self, name, fields):
            assert name == "INBOX"
            unseen = 5 if self.address == "secondary@example.test" else 2
            return "OK", [f"INBOX (MESSAGES 10 UNSEEN {unseen})".encode()]

        def logout(self):
            pass

    monkeypatch.setattr(webmail_polish, "_imap", lambda address, password: Mailbox(address))
    url = "/webmail/folder-counts?live=true"
    with TestClient(app) as client:
        assert client.get(url).status_code == 401
        client.cookies.set(webmail.settings.webmail_session_cookie_name, session("primary@example.test"))
        client.cookies.set(webmail.ACCOUNT_COOKIE, token)
        assert client.get(url).json()["items"][0]["unseen"] == 2
        result = client.get(url, headers=headers)
        assert "no-store" in result.headers["cache-control"]
        assert result.json() == {"address": "secondary@example.test",
                                 "items": [{"name": "INBOX", "messages": 10, "unseen": 5}]}
        assert scans == []
        assert client.get("/webmail/folder-counts").is_success
        assert scans


def test_saved_templates_and_named_signatures_are_mailbox_scoped(accounts):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.v1 import webmail_compose_tools as tools

    store, _, session = accounts
    app = FastAPI()
    app.include_router(tools.router)
    first = session(f"{secrets.token_hex(8)}@example.test")
    other = session(f"{secrets.token_hex(8)}@example.test")
    paths = ["/webmail/compose-signatures", "/webmail/compose-templates"]
    try:
        with TestClient(app) as client:
            for path in paths:
                assert client.get(path).status_code == 401
            client.cookies.set(tools.HOSTED_COOKIE, first)
            for path in paths:
                data = {"name": " Test   entry "}
                is_signature = path.endswith("signatures")
                if is_signature:
                    data.update(is_default=True, html="<b>Example</b>")
                else:
                    data.update(subject="Saved", body_text="Draft")
                result = client.post(path, json=data)
                assert result.status_code == 201
                assert result.json()["name"] == "Test entry"
                url = path + "/" + result.json()["id"]
                if is_signature:
                    second = client.post(path, json={**data, "name": "Another"})
                    items = client.get(path).json()["items"]
                    assert [item["is_default"] for item in items] == [True, False]
                    assert items[0]["id"] == second.json()["id"]
                client.cookies.set(tools.HOSTED_COOKIE, other)
                assert client.get(path).json() == {"items": []}
                assert client.put(url, json=data).status_code == 404
                assert client.delete(url).status_code == 404
                client.cookies.set(tools.HOSTED_COOKIE, first)
                updated = client.put(url, json={**data, "name": "Updated"})
                assert updated.json()["name"] == "Updated"
                assert client.delete(url).status_code == 204
                assert client.delete(url).status_code == 404
    finally:
        for token in (first, other):
            for collection in ("signatures", "templates"):
                store.delete(tools._hash_key(tools._mailbox_key(token), collection))
