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

    def test_session_advertises_only_an_installed_inbox(self):
        headers = self.user("first")
        path = "/api/v1/billing/session"
        result = self.client.get(path, headers=headers)
        self.assertEqual(result.headers["X-Ithute-Inbox"], "v1")
        self.assertNotIn("X-Ithute-Inbox", self.client.get(path).headers)
        plain = FastAPI()
        self.login.install(plain, "billing")
        with TestClient(plain) as client:
            response = client.get(path, headers=headers)
            self.assertEqual(response.json(), result.json())
            self.assertNotIn("X-Ithute-Inbox", response.headers)

    def test_older_pages_stay_scoped_and_stable(self):
        headers = self.user("first")
        other = self.user("second")
        with patch("ithute_shared.login.notices.time", return_value=123):
            ids = [
                self.inbox.post("one", "first", str(n), "Ready", "Private")
                for n in range(102)
            ]
        expected = sorted(ids, reverse=True)
        first = self.client.get(self.base, headers=headers).json()
        self.assertEqual(set(first), {"items", "enabled", "more"})
        self.assertEqual([i["id"] for i in first["items"]], expected[:50])
        self.assertTrue(first["more"])
        anchor = first["items"][-1]["id"]
        self.inbox.post("one", "first", "new", "Newer", "Private")
        self.client.post(
            f"{self.base}/{anchor}/read", headers=headers
        ).raise_for_status()
        url = f"{self.base}?before={anchor}"
        page = self.client.get(url, headers=headers)
        self.assertIn("no-store", page.headers["cache-control"])
        self.assertEqual([i["id"] for i in page.json()["items"]], expected[50:100])
        self.assertTrue(page.json()["more"])
        self.assertEqual(self.client.get(url, headers=headers).json(), page.json())
        last = self.client.get(
            self.base, params={"before": expected[99]}, headers=headers
        ).json()
        self.assertEqual([i["id"] for i in last["items"]], expected[100:])
        self.assertFalse(last["more"])
        self.assertEqual(
            self.client.get(
                self.base, params={"before": expected[-1]}, headers=headers
            ).json()["items"],
            [],
        )
        for invalid in (
            self.client.get(url, headers=other),
            self.client.get(self.base, params={"before": "0" * 32}, headers=headers),
        ):
            self.assertEqual(invalid.status_code, 404)
            self.assertIn("no-store", invalid.headers["cache-control"])
            self.assertNotIn(anchor, invalid.text)
        self.assertEqual(
            self.client.get(url.replace("/one/", "/two/"), headers=headers).status_code,
            403,
        )
        self.login.change("one", "first", active=False)
        self.assertEqual(self.client.get(url, headers=headers).status_code, 401)

    def test_invalid_or_hidden_page_anchor(self):
        headers = self.user("first")
        key = self.inbox.post("one", "first", "event", "Ready", "Private")
        for query in ("before=", "before=invalid", f"before={key}&before={key}"):
            response = self.client.get(f"{self.base}?{query}", headers=headers)
            self.assertEqual(response.status_code, 400)
            self.assertIn("no-store", response.headers["cache-control"])
        with self.engine.begin() as db:
            db.execute(notices.update().values(visible=False))
        response = self.client.get(self.base, params={"before": key}, headers=headers)
        self.assertEqual(response.status_code, 404)

    def test_ambiguous_notice_cannot_advance_or_mark_two_records(self):
        headers = self.user("first")
        key = self.inbox.post("one", "first", "original", "Ready", "Private")
        self.inbox.post("one", "first", "other", "Ready", "Another")
        with self.engine.begin() as db:
            db.execute(notices.update().values(id=key))
        page = self.client.get(self.base, params={"before": key}, headers=headers)
        mark = self.client.post(f"{self.base}/{key}/read", headers=headers)
        self.assertEqual((page.status_code, mark.status_code), (404, 404))
        with self.engine.connect() as db:
            self.assertEqual(db.scalars(select(notices.c.read_at)).all(), [None, None])
