"""No network, real mailbox data or live database required."""
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.v1 import office_cloud as routes
from app.services import office_cloud as store

ADDRESS = "office@example.invalid"
DOC = "a" * 32


@pytest.fixture
def cloud(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    store.versions.create(engine)
    app = FastAPI()
    app.include_router(routes.router)

    def database():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[routes.get_db] = database
    monkeypatch.setattr(routes, "_scoped_credentials", lambda req, token: (ADDRESS, ""))
    monkeypatch.setattr(routes.imail_archive, "owner", lambda db, address: "mailbox-one")
    provider = SimpleNamespace(address=ADDRESS, username=ADDRESS, imap_host="mail.example.invalid",
                               imap_port=993, imap_security="ssl")
    monkeypatch.setattr(routes, "session_config", lambda token: provider)
    with TestClient(app) as client:
        yield client, engine, provider
    engine.dispose()


@pytest.mark.parametrize("kind", ["docx", "xlsx", "pptx"])
def test_versions_and_ownership(cloud, kind):
    client, engine, provider = cloud
    prefix = "/webmail/office/"
    base = dict(address=ADDRESS, kind=kind)
    def post(path, **kwargs):
        return client.post(prefix+path, json={**base, **kwargs})
    listing = post("list")
    assert listing.json()["items"] == [] and "no-store" in listing.headers["cache-control"]
    assert post("list", address="someone@example.invalid").status_code == 403
    key = dict(document=DOC, scope=listing.json()["scope"])
    def save(previous, value):
        page = dict(title="", text=value, cells={})
        if kind == "xlsx":
            page.update(text="", cells={"A1":value,"B1":"=2+3"}, fx={"B1":True})
        if kind == "docx":
            page["formats"] = [{"bold":True}]
        if kind == "pptx":
            page.update(theme=2, layout=1)
        return post("save", **key, previous=previous, title="Private title", pages=[page])

    assert save(0,"Sensitive").json()["revision"] == 1
    assert save(0,"Sensitive").json()["revision"] == 1
    assert save(0,"conflict").status_code == 409
    with engine.connect() as conn:
        raw = conn.execute(select(store.versions)).one()
        assert "Sensitive" not in raw.payload and "Private title" not in raw.title
    for i in range(1,7):
        assert save(i,"Sensitive"+str(i)).json()["revision"] == i+1
    assert len(post("list").json()["items"]) == 1
    assert [r["revision"] for r in post("history", **key).json()["items"]] == [7,6,5,4,3]
    assert post("open", **key, revision=1).status_code == 404
    assert "Sensitive2" in post("open", **key, revision=3).text
    assert post("remove", **key, revision=3).status_code == 409
    prefix = "/webmail/external/office/"
    assert post("list").json()["items"] == []
    assert post("open", **key, revision=7).status_code == 403
    external = dict(document=DOC, scope=post("list").json()["scope"])
    provider.imap_host = "different.example.invalid"
    assert post("open", **external, revision=1).status_code == 403
    assert client.post(prefix+"list", json=base, headers={"x-imail-account-id":"wrong"}).status_code == 403
    prefix = "/webmail/office/"
    assert post("remove", **key, revision=7).json()["removed"]
    assert post("list").json()["items"] == []
    assert save(7,"stale").status_code == 409


def test_reject_bad_editor_state(cloud):
    client, _, _ = cloud
    for page in [dict(text="a",title="",cells={},formats=[{},{}]),
                 dict(text="",title="",cells={"A1":"1"}),dict(text="",title="",cells={},layout=8)]:
        result = client.post("/webmail/office/save",json=dict(address=ADDRESS,kind="docx",
            scope="0"*64,document=DOC,title="test",previous=0,pages=[page]))
        assert result.status_code == 422


def test_office_schema_compatibility():
    from app.main import app

    schema = app.openapi()
    component = "app__services__office_cloud__Document"
    assert component in schema["components"]["schemas"]
    for scope, path in (("hosted", "webmail"), ("external", "webmail/external")):
        for action in ("list", "history", "open", "save", "remove"):
            operation = schema["paths"][f"/api/v1/{path}/office/{action}"]["post"]
            assert operation["operationId"] == (
                f"office_{scope}_{action}_api_v1_{path.replace('/', '_')}_office_{action}_post"
            )
            if action == "history":
                body = operation["requestBody"]["content"]["application/json"]["schema"]
                assert body["$ref"] == f"#/components/schemas/{component}"
