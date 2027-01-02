"""Office can run against an injected database without importing the mail host."""

import unittest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import MetaData, create_engine
from sqlalchemy.orm import Session

from ithute_office.cloud import (
    Document,
    Library,
    Revision,
    Snapshot,
    VersionStore,
    register_versions,
)


class CloudTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        table = register_versions(MetaData())
        table.create(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        # Reversible test double for the host's secret service.
        self.store = VersionStore(
            table, lambda s: "stored:" + s, lambda s: s.removeprefix("stored:")
        )
        self.owner = "a" * 64
        self.key = dict(
            address="qa@example.invalid",
            kind="docx",
            scope=self.owner,
            document="b" * 32,
        )

    def save(self, previous, text):
        request = Snapshot(
            **self.key,
            previous=previous,
            title="Example",
            pages=[dict(title="", text=text, cells={})],
        )
        return self.store.write(self.db, self.owner, request)

    def test_retry_conflict_and_recovery(self):
        self.save(0, "original")
        self.assertEqual(self.save(0, "original")["revision"], 1)
        with self.assertRaises(HTTPException) as conflict:
            self.save(0, "another edit")
        self.assertEqual(conflict.exception.status_code, 409)
        for previous in range(1, 7):
            self.save(previous, str(previous))
        rows = self.store.history(self.db, self.owner, Document(**self.key))["items"]
        self.assertEqual([v["revision"] for v in rows], [7, 6, 5, 4, 3])
        restored = self.store.read(
            self.db, self.owner, Revision(**self.key, revision=3)
        )
        self.assertEqual(restored["pages"][0]["text"], "2")

    def test_heads_ignore_clock_regression_and_isolate_owner_and_format(self):
        from datetime import datetime, timezone

        self.save(0, "original")
        self.save(1, "current")
        other = "c" * 64
        sibling = "d" * 32
        same = self.key["document"]
        for scope, document, kind, count in (
            (other, same, "docx", 3),
            (self.owner, sibling, "docx", 2),
            (self.owner, "e" * 32, "xlsx", 1),
        ):
            fields = dict(self.key, scope=scope, document=document, kind=kind)
            for previous in range(count):
                self.store.write(
                    self.db,
                    scope,
                    Snapshot(
                        **fields,
                        previous=previous,
                        title=f"Copy {previous}",
                        pages=[dict(title="", text="", cells={})],
                    ),
                )
        table = self.store.versions
        # Identical head times require deterministic document order.
        for revision, year in ((1, 2025), (2, 2024)):
            self.db.execute(
                table.update()
                .where(table.c.revision == revision)
                .values(created=datetime(year, 1, 1, tzinfo=timezone.utc))
            )
        query = Library(address=self.key["address"], kind="docx")
        rows = self.store.listing(self.db, self.owner, query)["items"]
        self.assertEqual(
            [(r["document"], r["revision"], r["title"]) for r in rows],
            [(same, 2, "Example"), (sibling, 2, "Copy 1")],
        )
        self.assertEqual(rows[0]["updated"], "2024-01-01T00:00:00+00:00")
        history = self.store.history(self.db, self.owner, Document(**self.key))
        self.assertEqual(rows[0], history["items"][0])
        alternate = self.store.listing(self.db, other, query)["items"]
        self.assertEqual([r["revision"] for r in alternate], [3])
        self.assertEqual(alternate[0]["title"], "Copy 2")

    def test_summary_converts_offset_across_midnight(self):
        from datetime import datetime, timedelta, timezone
        from types import SimpleNamespace

        row = SimpleNamespace(
            document=self.key["document"],
            title="stored:Example",
            revision=1,
            created=datetime(2025, 1, 1, 1, tzinfo=timezone(timedelta(hours=2))),
        )
        self.assertEqual(
            self.store.summary(row)["updated"], "2024-12-31T23:00:00+00:00"
        )

    def test_retention_does_not_free_document_identity_for_another_kind(self):
        from ithute_office.cloud.store import KEEP

        for previous in range(KEEP + 1):
            self.save(previous, "original")
        snapshot = Snapshot(
            **dict(self.key, kind="xlsx"),
            previous=0,
            title="Sheet",
            pages=[dict(title="", text="", cells={})],
        )
        with self.assertRaises(HTTPException) as conflict:
            self.store.write(self.db, self.owner, snapshot)
        self.assertEqual(conflict.exception.status_code, 409)
        self.db.rollback()
        history = self.store.history(self.db, self.owner, Document(**self.key))
        self.assertEqual(
            [item["revision"] for item in history["items"]],
            list(range(KEEP + 1, 1, -1)),
        )
        other = "c" * 64
        saved = self.store.write(
            self.db, other, snapshot.model_copy(update={"scope": other})
        )
        self.assertEqual(saved["revision"], 1)
        self.assertEqual(self.save(KEEP + 1, "new")["revision"], KEEP + 2)

    def test_another_owner_cannot_read_or_remove(self):
        self.save(0, "private")
        other = "c" * 64
        for operation in (self.store.read, self.store.remove):
            with self.assertRaises(HTTPException) as denied:
                operation(self.db, other, Revision(**self.key, revision=1))
            self.assertEqual(denied.exception.status_code, 403)
        query = Library(address=self.key["address"], kind="docx")
        self.assertEqual(self.store.listing(self.db, other, query)["items"], [])
        self.assertEqual(
            len(self.store.listing(self.db, self.owner, query)["items"]), 1
        )

    def test_formula_flags_require_a_formula(self):
        with self.assertRaises(ValidationError):
            Snapshot(
                **dict(self.key, kind="xlsx"),
                previous=0,
                title="Sheet",
                pages=[
                    dict(title="Sales", text="", cells={"A1": "42"}, fx={"A1": True})
                ],
            )

    def test_standalone_cloud_rechecks_owner_and_permissions(self):
        from types import SimpleNamespace
        import asyncio
        import json
        from sqlalchemy.pool import StaticPool
        from ithute_office import create_app
        from ithute_office.cloud import endpoints

        engine = create_engine(
            "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
        )
        self.addCleanup(engine.dispose)
        self.store.versions.create(engine)

        def session():
            with Session(engine) as db:
                yield db

        actor = SimpleNamespace(
            tenant="one", subject="user", permissions={"office.documents"}
        )
        owners = {("one", "user"): self.owner, ("two", "user"): "c" * 64}

        def bind(tenant, subject):
            scope = owners.get((tenant, subject))
            return (self.key["address"], scope) if scope else None

        def install(app, product):
            self.assertEqual(product, "office")
            return SimpleNamespace(authenticate=lambda: actor)

        cloud = SimpleNamespace(
            routes=lambda prefix, resolve: endpoints(
                prefix, resolve, get_db=session, store=self.store
            )
        )
        app = create_app(
            login=SimpleNamespace(install=install), owner=bind, cloud=cloud
        )

        # Exercise the standalone ASGI application without a network client.
        async def request(name, fields):
            messages = []

            async def receive():
                return {
                    "type": "http.request",
                    "body": json.dumps(fields).encode(),
                    "more_body": False,
                }

            async def send(message):
                messages.append(message)

            await app(
                {
                    "type": "http",
                    "http_version": "1.1",
                    "scheme": "https",
                    "method": "POST",
                    "path": "/api/v1/office/documents/" + name,
                    "query_string": b"",
                    "headers": [(b"content-type", b"application/json")],
                },
                receive,
                send,
            )
            start, body = messages
            return SimpleNamespace(
                status_code=start["status"],
                headers={k.decode(): v.decode() for k, v in start["headers"]},
                data=json.loads(body["body"]),
            )

        def call(name, **fields):
            return asyncio.run(request(name, fields))

        old = dict(**self.key, revision=1)
        for tenant in ("one", "two"):
            actor.tenant = tenant
            scope = owners[(tenant, "user")]
            identity = dict(self.key, scope=scope)
            library = call("list", address=self.key["address"], kind="docx")
            self.assertEqual(library.data, dict(scope=scope, kind="docx", items=[]))
            self.assertIn("no-store", library.headers["cache-control"])
            page = dict(title="", text="Private " + tenant, cells={})
            reply = call("save", **identity, previous=0, title=tenant, pages=[page])
            self.assertEqual(reply.status_code, 200)
            self.assertEqual(reply.data["scope"], scope)
            loaded = call("open", **identity, revision=1)
            self.assertEqual(loaded.data["pages"], [page])
            self.assertEqual(loaded.data["kind"], "docx")
            self.assertEqual(loaded.data["scope"], scope)
            self.assertEqual(call("history", **identity).data["scope"], scope)

        for action in ("open", "remove"):
            self.assertEqual(call(action, **old).status_code, 403)
        self.assertEqual(call("history", **self.key).status_code, 403)
        actor.tenant = "one"
        self.assertEqual(call("open", **old).data["title"], "one")
        self.assertEqual(call("open", **dict(old, kind="xlsx")).status_code, 404)
        actor.permissions.clear()
        self.assertEqual(call("open", **old).status_code, 403)
        actor.permissions.add("office.documents")
        actor.subject = "unmapped"
        self.assertEqual(call("open", **old).status_code, 403)
