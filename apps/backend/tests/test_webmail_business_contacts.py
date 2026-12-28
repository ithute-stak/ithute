from pathlib import Path

from app.services import webmail_polish


class _FakeRedis:
    def __init__(self):
        self.values: dict[str, str] = {}
        self.hashes: dict[str, dict[str, str]] = {}
        self.lists: dict[str, list[str]] = {}

    def pipeline(self):
        return self

    def execute(self):
        pass

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value):
        self.values[key] = value

    def setex(self, key: str, ttl: int, value: str):
        assert ttl == webmail_polish.PRESENCE_TTL_SECONDS
        self.values[key] = value

    def mget(self, keys: list[str]):
        return [self.values.get(key) for key in keys]

    def hget(self, key: str, field: str):
        return self.hashes.get(key, {}).get(field)

    def hset(self, key: str, field: str, value: str):
        self.hashes.setdefault(key, {})[field] = value

    def hgetall(self, key: str):
        return dict(self.hashes.get(key, {}))

    def lpush(self, key: str, value: str):
        self.lists.setdefault(key, []).insert(0, value)

    def rpush(self, key: str, value: str):
        self.lists.setdefault(key, []).append(value)

    def ltrim(self, key: str, start: int, end: int):
        rows = self.lists.setdefault(key, [])
        if start < 0:
            start = max(0, len(rows) + start)
        if end < 0:
            end = len(rows) + end
        self.lists[key] = rows[start : end + 1]

    def lrange(self, key: str, start: int, end: int):
        rows = self.lists.get(key, [])
        if start < 0:
            start = max(0, len(rows) + start)
        if end < 0:
            end = len(rows) + end
        return rows[start : end + 1]


def test_presence_only_marks_active_imail_sessions(monkeypatch):
    fake = _FakeRedis()
    monkeypatch.setattr(webmail_polish, "_redis", lambda: fake)

    webmail_polish.touch_presence("Person@Example.com")
    presence = webmail_polish.contact_presence(["person@example.com", "external@example.net"])

    assert presence["person@example.com"] is True
    assert presence["external@example.net"] is False


def test_relationship_metadata_notes_tasks_pin_and_internal_chat(monkeypatch):
    fake = _FakeRedis()
    monkeypatch.setattr(webmail_polish, "_redis", lambda: fake)

    webmail_polish.save_contact("owner@ithute.co.ls", "client@example.com", "Client")
    pinned = webmail_polish.set_contact_pinned("owner@ithute.co.ls", "client@example.com", True)
    note = webmail_polish.add_relationship_note("owner@ithute.co.ls", "client@example.com", "Quotation sent")
    task = webmail_polish.add_relationship_task("owner@ithute.co.ls", "client@example.com", "Follow up", "2026-10-05T09:00")
    chat = webmail_polish.send_internal_chat("owner@ithute.co.ls", "colleague@ithute.co.ls", "Are you online?")

    contact = webmail_polish.contacts("owner@ithute.co.ls")[0]
    assert pinned["pinned"] is True
    assert contact["pinned"] is True
    assert contact["domain"] == "example.com"
    assert note["text"] == "Quotation sent"
    assert webmail_polish.relationship_notes("owner@ithute.co.ls", "client@example.com")[0]["text"] == "Quotation sent"
    assert task["text"] == "Follow up"
    assert webmail_polish.relationship_tasks("owner@ithute.co.ls", "client@example.com")[0]["due_at"] == "2026-10-05T09:00"
    assert chat["to"] == "colleague@ithute.co.ls"
    assert webmail_polish.internal_chat_messages("owner@ithute.co.ls", "colleague@ithute.co.ls")[0]["text"] == "Are you online?"


def test_internal_chat_rejects_external_domains(monkeypatch):
    fake = _FakeRedis()
    monkeypatch.setattr(webmail_polish, "_redis", lambda: fake)

    try:
        webmail_polish.send_internal_chat("owner@ithute.co.ls", "external@example.com", "hello")
    except webmail_polish.WebmailError as exc:
        assert "same company domain" in str(exc)
    else:
        raise AssertionError("external-domain chat should be rejected")


def test_business_contact_routes_and_workspace_contract_exist():
    root = Path(__file__).parents[1]
    from app.main import app

    paths = app.openapi()["paths"]
    ui_source = (root.parent / "frontend" / "app" / "webmail" / "hosted-workspace.tsx").read_text(encoding="utf-8")
    workspace_source = (root.parent / "frontend" / "app" / "webmail" / "business-contact-workspace.tsx").read_text(encoding="utf-8")

    for route, method, status in (
        ("business-contacts", "get", "200"),
        ("business-conversation", "get", "200"),
        ("business-workspace", "get", "200"),
        ("business-contacts/pin", "put", "200"),
        ("business-notes", "post", "201"),
        ("business-tasks", "post", "201"),
        ("business-chat", "post", "201"),
        ("business-chat", "get", "200"),
        ("business-changes", "get", "200"),
        ("contacts", "get", "200"),
        ("contacts", "post", "201"),
        ("external/contacts", "get", "200"),
        ("external/contacts", "post", "201"),
    ):
        assert status in paths[f"/api/v1/webmail/{route}"][method]["responses"]
    assert "Business contacts" in ui_source
    assert "contactGroups.map(" in ui_source
    assert "onClick={() => openBusinessContact(contact)}" in ui_source
    assert "setActiveBusinessContact(contact.email)" in ui_source
    assert "BusinessContactWorkspace" in ui_source
    assert '"documents"' in workspace_source
    assert '"people"' in workspace_source
    assert '"notes"' in workspace_source
    assert '"activity"' in workspace_source
    assert '"chat"' in workspace_source


def test_business_workspace_scopes_contacts_and_internal_chat(monkeypatch):
    from app.api.v1 import webmail as routes

    owner = "owner@example.org"
    coworker = "team@example.org"
    client = "client@example.net"
    fake = _FakeRedis()
    monkeypatch.setattr(webmail_polish, "_redis", lambda: fake)
    monkeypatch.setattr(routes, "_scoped_credentials", lambda request, token: (owner, "test"))
    monkeypatch.setattr(routes, "_business_conversation_rows", lambda *args: [])
    monkeypatch.setattr(routes, "shared_contacts", lambda address: [])
    webmail_polish.save_contact(owner, client, "Client")
    webmail_polish.save_contact(owner, coworker, "Team")
    webmail_polish.save_contact("other@example.org", "private@example.net", "Private")
    rows = routes.get_business_contacts(None, limit=50, token=None)["items"]
    assert {row["email"] for row in rows} == {client, coworker}
    external = routes.get_business_workspace(None, client, token=None)
    assert external["contact"]["name"] == "Client"
    assert external["overview"]["internal_chat"] is False
    assert external["chat"] == []
    assert [row["email"] for row in external["company"]["people"]] == [client]
    assert routes.get_business_workspace(None, coworker, token=None)["overview"]["internal_chat"] is True


def test_relationship_sync_is_lightweight_and_scoped(monkeypatch):
    from fastapi import Response
    from app.api.v1 import webmail as routes

    store = _FakeRedis()
    monkeypatch.setattr(webmail_polish, "_redis", lambda: store)
    monkeypatch.setattr(routes, "_scoped_credentials", lambda request, token: (token, "test"))
    owner, peer = "a@example.org", "client@example.net"

    def read(since="", address=owner, email=peer):
        response = Response()
        result = routes.get_business_changes(None, response, email, since, address)
        assert "no-store" in response.headers["Cache-Control"]
        return result

    previous = read()["revision"]
    assert read(previous) == {"revision": previous}
    webmail_polish.set_contact_pinned(owner, peer, True)
    state = read(previous)
    assert state["pinned"]
    assert read(email=None) == {"revision": state["revision"]}
    webmail_polish.add_relationship_note(owner, peer, "Private")
    state = read(state["revision"])
    assert state["notes"][0]["text"] == "Private"
    webmail_polish.add_relationship_task(owner, peer, "Follow up")
    state = read(state["revision"])
    assert state["tasks"][0]["text"] == "Follow up"
    assert read(state["revision"]) == {"revision": state["revision"]}
    for other in [read(address="b@example.org"), read(email="other@example.net")]:
        assert not other["notes"] and not other["tasks"] and not other["pinned"]
    webmail_polish.set_contact_pinned(owner, peer, False)
    assert read(state["revision"])["pinned"] is False


def test_contact_http_contract_and_mailbox_scope(client, monkeypatch):
    from app.api.v1 import external_webmail_preferences as external
    from app.api.v1 import webmail

    fake = _FakeRedis()
    monkeypatch.setattr(webmail_polish, "_redis", lambda: fake)
    monkeypatch.setattr(webmail, "_scoped_credentials", lambda *_: ("owner@company.org", "test"))
    monkeypatch.setattr(external, "_address", lambda _: "other@company.org")
    monkeypatch.setattr(webmail, "_business_conversation_rows", lambda *_: [])
    base = "/api/v1/webmail"
    peer = "person@example.org"
    payload = {"name": "Customer", "email": peer}
    for prefix in ("", "/external"):
        url = f"{base}{prefix}/contacts"
        assert client.get(url).json() == {"items": []}
        assert client.post(url, json=payload).status_code == 201
        assert client.get(url, params={"q": "CUSTOM"}).json()["items"][0]["email"] == peer
        assert client.get(url, params={"q": "x" * 256}).status_code == 422
    assert client.put(f"{base}/business-contacts/pin", json={"email": peer}).status_code == 200
    assert client.get(f"{base}/external/contacts").json()["items"][0]["pinned"] is False
    assert client.get(f"{base}/business-contacts").json()["items"][0]["pinned"] is True
    for kind in ("notes", "tasks"):
        result = client.post(f"{base}/business-{kind}", json={"email": peer, "text": kind})
        assert result.status_code == 201
    changes = client.get(f"{base}/business-changes", params={"email": peer})
    assert changes.headers["cache-control"] == "private, no-store"
    workspace = client.get(f"{base}/business-workspace", params={"email": peer}).json()
    for kind in ("notes", "tasks"):
        assert workspace[kind] == changes.json()[kind]
        assert workspace[kind][0]["text"] == kind
    assert client.post(f"{base}/business-chat", json={"email": peer, "text": "test"}).status_code == 422
