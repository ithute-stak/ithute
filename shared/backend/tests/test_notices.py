from unittest import TestCase
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool
from ithute_shared.login import ProductLogin
from ithute_shared.login.storage import metadata, deployment
from ithute_shared.login.notices import ProductInbox, metadata as inbox_tables, notices


class InboxTests(TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            poolclass=StaticPool,
            connect_args={"check_same_thread": False},
            execution_options={"schema_translate_map": {"product_login": None}},
        )
        self.addCleanup(self.engine.dispose)
        metadata.create_all(self.engine)
        inbox_tables.create_all(self.engine)
        with self.engine.begin() as db:
            db.execute(deployment.insert().values(product="billing"))
        self.login = ProductLogin("billing", self.engine)
        self.app = FastAPI()
        self.login.install(self.app, "billing")
        self.inbox = ProductInbox(self.login)
        self.inbox.install(self.app)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        self.base = "/api/v1/billing/tenants/one/inbox"

    def user(self, subject):
        # The fixture only exercises session and inbox boundaries.
        with patch("ithute_shared.login.derive", return_value="test-only"):
            self.login.provision(
                "one", subject, subject, [], password="fixture secret only"
            )
            token = self.login.local("one", subject, "fixture secret only")["token"]
        return {"Authorization": "Bearer " + token}

    def test_private_and_idempotent(self):
        headers = self.user("first")
        other = self.user("second")
        args = ("one", "first", "order:1", "Ready", "Private example")
        key = self.inbox.post(*args)
        self.assertEqual(key, self.inbox.post(*args))
        with self.assertRaises(ValueError):
            self.inbox.post(*args[:-1], "changed")
        self.assertEqual(self.client.get(self.base).status_code, 401)
        self.assertEqual(
            self.client.get(
                self.base.replace("/one/", "/two/"), headers=headers
            ).status_code,
            403,
        )
        self.assertEqual(self.client.get(self.base, headers=other).json()["items"], [])
        result = self.client.get(self.base, headers=headers)
        self.assertIn("no-store", result.headers["cache-control"])
        self.assertEqual(len(result.json()["items"]), 1)
        self.assertNotIn("order:1", result.text)
        read = self.base + "/" + key + "/read"
        self.assertEqual(self.client.post(read, headers=other).status_code, 404)
        seen = self.client.post(read, headers=headers).json()["read_at"]
        self.assertEqual(
            self.client.post(read, headers=headers).json()["read_at"], seen
        )
        self.assertEqual(
            self.client.get(self.base, headers=headers).json()["items"][0]["read_at"],
            seen,
        )

    def test_preference_and_revocation(self):
        headers = self.user("first")
        url = self.base + "/preferences"
        self.assertFalse(
            self.client.put(url + "?enabled=false", headers=headers).json()["enabled"]
        )
        args = ("one", "first", "private-event", "Secret title", "Secret body")
        self.assertIsNone(self.inbox.post(*args))
        self.assertTrue(
            self.client.put(url + "?enabled=true", headers=headers).json()["enabled"]
        )
        self.assertIsNone(self.inbox.post(*args))
        with self.engine.connect() as db:
            self.assertNotIn("Secret", repr(db.execute(select(notices)).all()))
        self.login.change("one", "first", active=False)
        self.assertEqual(self.client.get(self.base, headers=headers).status_code, 401)
        with self.assertRaises(ValueError):
            self.inbox.post(*args)
