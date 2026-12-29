import time
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool
from ithute_shared.login import ProductLogin
from ithute_shared.login.storage import accounts, metadata, deployment, sessions
from ithute_shared import ProductSession


class LocalTests(TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            poolclass=StaticPool,
            connect_args={"check_same_thread": False},
            execution_options={"schema_translate_map": {"product_login": None}},
        )
        self.addCleanup(self.engine.dispose)
        metadata.create_all(self.engine)
        with self.engine.begin() as db:
            db.execute(deployment.insert().values(product="billing"))
        self.login = ProductLogin("billing", self.engine)
        app = FastAPI()
        self.login.install(app, "billing")
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.base = "/api/v1/billing"
        self.data = dict(
            tenant="one", username="Example", password="synthetic long passphrase"
        )
        self.login.provision(
            "one",
            "employee",
            "example",
            ["billing.read"],
            password=self.data["password"],
        )

    def sign(self, **changes):
        return self.client.post(
            self.base + "/auth/login", json={**self.data, **changes}
        )

    def bearer(self):
        response = self.sign()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("no-store", response.headers["cache-control"])
        return {"Authorization": "Bearer " + response.json()["token"]}

    def current(self, headers):
        return self.client.get(self.base + "/session", headers=headers)

    def test_credentials_and_revocation(self):
        h = self.bearer()
        self.assertEqual(self.current(h).json()["permissions"], ["billing.read"])
        with self.engine.connect() as db:
            self.assertNotIn(
                self.data["password"], repr(db.execute(select(accounts)).all())
            )
            self.assertNotIn(
                h["Authorization"][7:], repr(db.execute(select(sessions)).all())
            )
        self.assertEqual(
            self.client.post(self.base + "/auth/logout", headers=h).status_code, 200
        )
        self.assertEqual(self.current(h).status_code, 401)
        h = self.bearer()
        self.login.change("one", "employee", permissions=[])
        self.assertEqual(self.current(h).status_code, 401)
        h = self.bearer()
        self.assertEqual(self.current(h).json()["permissions"], [])
        self.login.change("one", "employee", active=False)
        self.assertEqual(self.current(h).status_code, 401)
        self.assertEqual(self.sign().status_code, 401)

    def test_failures_and_scope(self):
        with self.assertRaises(ValueError):
            ProductLogin("office", self.engine)
        with self.assertRaises(ValueError):
            self.login.install(FastAPI(), "office")
        for change in [
            dict(tenant="two"),
            dict(username="unknown"),
            dict(password="no"),
            dict(permissions=["platform.owner"]),
        ]:
            response = self.sign(**change)
            self.assertEqual(response.status_code, 401)
            self.assertNotIn(self.data["password"], response.text)
        self.assertEqual(
            self.client.get(self.base + "/auth/sso/start?tenant=one").status_code, 404
        )
        with patch("ithute_shared.login.time", return_value=10):
            old = self.bearer()
        self.assertEqual(self.current(old).status_code, 401)

    def test_backoff_and_reset(self):
        for _ in range(5):
            self.assertEqual(self.sign(password="bad").status_code, 401)
        self.assertEqual(self.sign().status_code, 401)
        self.login.change("one", "employee", password="different synthetic password")
        self.assertEqual(self.sign().status_code, 401)
        self.assertEqual(
            self.sign(password="different synthetic password").status_code, 200
        )

    def test_federated_link_is_explicit_and_scoped(self):
        issuer = "https://identity.example"
        identity = SimpleNamespace(issuer=issuer)
        login = ProductLogin("billing", self.engine, identity=identity)
        login.provision(
            "one", "linked", "another", ["billing.read"], external_id="remote"
        )
        until = int(time.time()) + 120
        for tenant, source, subject in [
            ("one", issuer, "example"),  # Existing local username
            ("one", issuer, "employee"),  # Existing local subject
            ("one", issuer, "linked"),
            ("two", issuer, "remote"),
            ("one", "https://other.example", "remote"),
        ]:
            with self.subTest(tenant=tenant, issuer=source, subject=subject):
                self.assertIsNone(login.federated(tenant, source, subject, until))

        issued = login.federated("one", issuer, "remote", until)
        self.assertEqual(issued["expires_at"], until)
        # The handoff must never work as a bearer token before SSO finishes.
        self.assertIsNone(login.resolve(issued["token"]))
        with patch("ithute_shared.login.time", return_value=until):
            self.assertIsNone(login.federated("one", issuer, "remote", until))

    def test_preserve_legacy_without_fallback(self):
        calls = []

        async def verify(token):
            calls.append(token)
            return ProductSession(
                "billing", "legacy", "one", frozenset(), int(time.time()) + 60
            )

        self.login.legacy = verify
        self.assertEqual(
            self.current({"Authorization": "Bearer existing"}).json()["subject"],
            "legacy",
        )
        self.assertEqual(
            self.current({"Authorization": "Bearer local.office.invalid"}).status_code,
            401,
        )
        self.assertEqual(calls, ["existing"])
