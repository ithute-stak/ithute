from time import time
from unittest import TestCase
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool

from ithute_shared import ProductAccess, ProductSession
from ithute_shared.documents import ProductDocuments, metadata, owner, versions


class FileTests(TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            poolclass=StaticPool,
            connect_args={"check_same_thread": False},
            execution_options={"schema_translate_map": {"product_documents": None}},
        )
        self.addCleanup(self.engine.dispose)
        metadata.create_all(self.engine)
        with self.engine.begin() as db:
            db.execute(owner.insert().values(product="office"))

        async def verify(token):
            tenant = "two" if token == "different" else "one"
            rights = {"office.files.read", "office.files.write", "office.reports.read"}
            if token == "reader":
                rights = {"office.files.read"}
            return ProductSession(
                "office", token, tenant, frozenset(rights), int(time()) + 120
            )

        app = FastAPI()
        ProductAccess("office", verify).install(app)
        self.objects = {}

        def seal(context, body):
            handle = uuid4().bytes
            self.objects[(context, handle)] = body
            return handle

        self.options = dict(
            seal=seal,
            unseal=lambda context, key: self.objects.get((context, key)),
            max_bytes=8,
            quota_bytes=12,
        )
        self.storage = ProductDocuments(self.engine, "office", **self.options)
        self.storage.install(app)
        self.app = app
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.root = "/api/v1/office/tenants/one/private-files"
        self.url = self.root + "/" + str(uuid4())
        self.headers = {"Authorization": "Bearer alice"}
        self.create = {
            **self.headers,
            "Content-Type": "application/octet-stream",
            "If-None-Match": "*",
        }

    def test_version_and_quota(self):
        result = self.client.put(self.url, content=b"first", headers=self.create)
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.headers["etag"], '"1"')
        self.assertEqual(
            self.client.put(
                self.url, content=b"again", headers=self.create
            ).status_code,
            412,
        )
        update = {
            **self.headers,
            "If-Match": '"1"',
            "Content-Type": "application/octet-stream",
        }
        self.assertEqual(
            self.client.put(self.url, content=b"second", headers=update).status_code,
            201,
        )
        self.assertEqual(
            self.client.put(self.url, content=b"again", headers=update).status_code, 412
        )
        self.assertEqual(
            self.client.get(self.url, headers=self.headers).content, b"second"
        )
        old = self.client.get(self.url + "?revision=1", headers=self.headers)
        self.assertEqual(old.content, b"first")
        self.assertIn("attachment", old.headers["content-disposition"])
        self.assertEqual(
            self.client.get(self.root, headers=self.headers).json()["items"][0][
                "latest"
            ],
            2,
        )
        self.assertEqual(
            self.client.put(
                self.url, content=b"third", headers={**update, "If-Match": '"2"'}
            ).status_code,
            413,
        )
        with self.engine.connect() as db:
            self.assertNotIn(
                b"first", db.scalars(select(versions.c.protected_data)).all()
            )
        self.objects.clear()
        self.assertEqual(
            self.client.get(self.url, headers=self.headers).status_code, 503
        )

    def test_access(self):
        with self.assertRaises(ValueError):
            ProductDocuments(self.engine, "billing", **self.options)
        self.assertEqual(
            self.client.put(
                self.url, content=b"test", headers=self.headers
            ).status_code,
            428,
        )
        self.assertEqual(
            self.client.put(
                self.url, content=b"too large", headers=self.create
            ).status_code,
            413,
        )
        self.assertEqual(
            self.client.put(
                self.url,
                content=b"test",
                headers={**self.create, "Authorization": "Bearer reader"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.put(self.url, content=b"test", headers=self.create).status_code,
            201,
        )
        self.assertEqual(
            self.client.get(
                self.url, headers={"Authorization": "Bearer bob"}
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                self.url, headers={"Authorization": "Bearer different"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                self.url.replace("/one/", "/two/"),
                headers={"Authorization": "Bearer different"},
            ).status_code,
            404,
        )

    def test_duplicate_precondition(self):
        headers = list(self.create.items()) + [("If-None-Match", "*")]
        self.assertEqual(
            self.client.put(self.url, content=b"file", headers=headers).status_code, 428
        )
        self.assertEqual(
            self.client.get(self.url, headers=self.headers).status_code, 404
        )

    def test_strict_version(self):
        self.assertEqual(
            self.client.put(self.url, content=b"a", headers=self.create).status_code,
            201,
        )
        headers = {
            **self.headers,
            "Content-Type": "application/octet-stream",
            "If-Match": '"01"',
        }
        self.assertEqual(
            self.client.put(self.url, content=b"b", headers=headers).status_code, 428
        )
        self.assertEqual(self.client.get(self.url, headers=self.headers).content, b"a")

    def test_storage_unavailable(self):
        versions.drop(self.engine)
        response = self.client.get(self.root, headers=self.headers)
        self.assertEqual(response.status_code, 503)
        self.assertIn("no-store", response.headers["cache-control"])
        self.assertNotIn("SELECT", response.text)
