"""Product-local document route contracts using synthetic in-memory storage.

The real disposable PostgreSQL/authentication and compiled editor gate is
separate. These tests do not establish encryption/key custody or live auth.
"""
from types import SimpleNamespace
from unittest import TestCase

from fastapi.testclient import TestClient
from sqlalchemy import MetaData, create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from ithute_office import create_app
from ithute_office.cloud import (OwnerDirectoryUnavailable, VersionStore, endpoints,
                                 register_versions)


class StandaloneDocuments(TestCase):
    def setUp(self):
        engine = create_engine("sqlite://", poolclass=StaticPool,
                               connect_args={"check_same_thread": False})
        self.addCleanup(engine.dispose)
        table = register_versions(MetaData())
        table.create(engine)
        store = VersionStore(table, lambda s: "fixture:" + s, lambda s: s.removeprefix("fixture:"))
        def session():
            with Session(engine) as db:
                yield db
        self.actor = SimpleNamespace(tenant="one", subject="person", permissions={"office.documents"})
        self.access = SimpleNamespace(authenticate=lambda: self.actor, licenses=None)
        self.scope = "a" * 64
        self.other = "c" * 64
        self.document = "b" * 32
        self.bindings = {("one", "person"): ("fixture@example.invalid", self.scope),
                         ("two", "person"): ("fixture@example.invalid", self.other)}
        self.login = SimpleNamespace(install=lambda *_: self.access)
        self.cloud = SimpleNamespace(
            get_db=session, store=store,
            routes=lambda prefix, resolve: endpoints(prefix, resolve, get_db=session, store=store),
        )
        self.owner = lambda tenant, subject: self.bindings.get((tenant, subject))
        self.path = "/api/v1/office/tenants/one/documents"
        self.app = create_app(login=self.login, cloud=self.cloud, owner=self.owner,
                              standalone_documents=True)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        self.rows = lambda: self._rows(engine, table)

    @staticmethod
    def _rows(engine, table):
        with engine.connect() as db:
            return list(db.execute(select(table).order_by(table.c.owner, table.c.document, table.c.revision)))

    def entry(self, text="synthetic page", **kw):
        return dict(scope=self.scope, document=self.document, kind="docx",
                    previous=0, title="Synthetic document", pages=[dict(title="", text=text, cells={})]) | kw

    def test_opt_in_and_legacy_route_unchanged(self):
        with self.assertRaises(ValueError):
            create_app(standalone_documents=True)
        with self.assertRaises(ValueError):
            create_app(standalone_documents="yes")
        normal = create_app(login=self.login, cloud=self.cloud, owner=self.owner)
        with TestClient(normal) as client:
            self.assertEqual(client.get(self.path, params={"action": "list", "kind": "docx"}).status_code, 404)
            self.assertEqual(client.post(self.path, json=self.entry()).status_code, 404)
            self.assertEqual(client.post("/api/v1/office/documents/list", json={
                "address": "fixture@example.invalid", "kind": "docx"}).status_code, 200)

    def test_read_only_exact_receipt_and_conflict(self):
        saved = self.client.post(self.path, json=self.entry())
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json()["scope"], self.scope)
        self.assertEqual((saved.json()["tenant"], saved.json()["product"]), ("one", "office"))
        self.assertEqual(saved.headers["cache-control"], "private, no-store")
        self.assertEqual(saved.json()["revision"], 1)
        before = self.rows()
        read = self.client.get(self.path, params={"action": "open", "kind": "docx",
            "scope": self.scope, "document": self.document, "revision": "1"})
        self.assertEqual(read.status_code, 200)
        self.assertEqual(read.json()["pages"], self.entry()["pages"])
        self.assertEqual(read.json()["title"], self.entry()["title"])
        self.assertEqual(self.client.get(self.path, params={"action": "history", "kind": "docx",
            "scope": self.scope, "document": self.document}).json()["items"][0]["revision"], 1)
        self.assertEqual(self.client.post(self.path, json=self.entry()).status_code, 200)
        self.assertEqual(self.client.post(self.path, json=self.entry("different")).status_code, 409)
        self.assertEqual(self.rows(), before)

    def test_denied_tenant_owner_role_licence_and_shape_do_not_mutate(self):
        original = self.rows()
        for field in ({"address": "other@example.invalid"}, {"tenant": "one"}, {"action": "remove"},
                      {"previous": True}, {"previous": "0"}, {"scope": self.other}):
            result = self.client.post(self.path, json=self.entry(**field))
            self.assertIn(result.status_code, (403, 422))
            self.assertNotIn("synthetic page", result.text)
        for params in ({"action": "remove", "kind": "docx"},
                       {"action": "list", "kind": "docx", "address": "fixture@example.invalid"},
                       [("action", "list"), ("action", "open"), ("kind", "docx")],
                       {"action": "open", "kind": "docx", "scope": self.scope,
                        "document": self.document, "revision": "01"}):
            self.assertEqual(self.client.get(self.path, params=params).status_code, 422)
        self.actor.tenant = "two"
        self.assertEqual(self.client.post(self.path, json=self.entry()).status_code, 403)
        self.actor.tenant = "one"
        self.actor.permissions = set()
        self.assertEqual(self.client.post(self.path, json=self.entry()).status_code, 403)
        self.actor.permissions = {"office.documents"}
        self.access.licenses = SimpleNamespace(permits=lambda *_: False)
        self.assertEqual(self.client.post(self.path, json=self.entry()).status_code, 403)
        self.access.licenses = None
        self.bindings.clear()
        self.assertEqual(self.client.post(self.path, json=self.entry()).status_code, 403)
        self.assertEqual(self.rows(), original)

    def test_directory_outage_fails_closed_and_can_recover(self):
        def lookup(tenant, subject):
            if unavailable:
                raise OwnerDirectoryUnavailable("sensitive synthetic detail")
            return self.owner(tenant, subject)

        unavailable = True
        app = create_app(login=self.login, cloud=self.cloud, owner=lookup,
                         standalone_documents=True)
        with TestClient(app) as client:
            before = self.rows()
            for request in (
                lambda: client.get(self.path, params={"action": "list", "kind": "docx"}),
                lambda: client.post(self.path, json=self.entry()),
                lambda: client.post("/api/v1/office/documents/list", json={
                    "address": "fixture@example.invalid", "kind": "docx"}),
            ):
                response = request()
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.headers["cache-control"], "no-store")
                self.assertEqual(response.json(), {"detail": "Office owner directory unavailable"})
                self.assertEqual(self.rows(), before)
            unavailable = False
            self.assertEqual(client.post(self.path, json=self.entry()).status_code, 200)
            self.assertEqual(len(self.rows()), 1)
