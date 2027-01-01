from unittest import TestCase
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool
from sqlalchemy.exc import OperationalError

from ithute_shared.login import ProductLogin
from ithute_shared.login.storage import metadata, deployment
from ithute_shared.login.lifecycle import Lifecycle, initialize, tickets


class LifecycleTests(TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite://",
            poolclass=StaticPool,
            connect_args={"check_same_thread": False},
            execution_options={"schema_translate_map": {"product_login": None}},
        )
        self.addCleanup(engine.dispose)
        metadata.create_all(engine)
        with engine.begin() as db:
            db.execute(deployment.insert().values(product="billing"))
        self.login = ProductLogin("billing", engine)
        initialize(engine, "billing")
        self.service = Lifecycle(self.login)
        self.secret = "synthetic password only"

    def test_registration_is_scoped_single_use_and_unprivileged(self):
        code = self.service.invite("one", "User")
        with self.login.engine.connect() as db:
            self.assertNotIn(code, repr(db.execute(select(tickets)).all()))
        for tenant, purpose in [("two", "register"), ("one", "recover")]:
            with self.assertRaises(ValueError):
                self.service.redeem(tenant, purpose, code, self.secret)
        with self.assertRaises(ValueError):
            self.service.redeem("one", "register", code, "short")
        subject = self.service.redeem("one", "register", code, self.secret)
        with self.assertRaises(ValueError):
            self.service.redeem("one", "register", code, self.secret)
        issued = self.login.local("one", "user", self.secret)
        session = self.login.resolve(issued["token"])
        self.assertEqual(session.subject, subject)
        self.assertEqual(session.permissions, frozenset())
        with self.assertRaises(ValueError):
            self.service.invite("one", "USER")

    def test_expired_and_replaced_invites(self):
        with patch("ithute_shared.login.lifecycle.time", return_value=100):
            first = self.service.invite("one", "User")
            second = self.service.invite("one", "user")
            with self.assertRaises(ValueError):
                self.service.redeem("one", "register", first, self.secret)
        with patch("ithute_shared.login.lifecycle.time", return_value=1000):
            with self.assertRaises(ValueError):
                self.service.redeem("one", "register", second, self.secret)

    def test_reset_revokes_sessions_and_preserves_permissions(self):
        self.login.provision("one", "s", "user", ["billing.read"], password=self.secret)
        old = self.login.local("one", "user", self.secret)["token"]
        first = self.service.recover("one", "s")
        code = self.service.recover("one", "s")
        with self.assertRaises(ValueError):
            self.service.redeem("one", "recover", first, self.secret)
        new = "different synthetic passphrase"
        self.service.redeem("one", "recover", code, new)
        self.assertIsNone(self.login.resolve(old))
        self.assertIsNone(self.login.local("one", "user", self.secret))
        issued = self.login.local("one", "user", new)
        self.assertEqual(
            self.login.resolve(issued["token"]).permissions, {"billing.read"}
        )
        code = self.service.recover("one", "s")
        self.login.change("one", "s", active=False)
        with self.assertRaises(ValueError):
            self.service.recover("one", "s")
        self.login.change("one", "s", active=True)
        with self.assertRaises(ValueError):
            self.service.redeem("one", "recover", code, new)

    def test_redeem_api_rejects_extra_fields_and_replay(self):
        app = FastAPI()
        self.login.install(app, "billing")
        methods = "/api/v1/billing/auth/methods"
        with TestClient(app) as client:
            self.assertNotIn("lifecycle", client.get(methods).json())
        self.service.install(app)
        with TestClient(app) as client:
            self.assertIs(client.get(methods).json()["lifecycle"], True)
        payload = dict(
            tenant="one",
            purpose="register",
            token=self.service.invite("one", "NewUser"),
            password=self.secret,
        )
        url = "/api/v1/billing/auth/account/redeem"
        with TestClient(app) as client:
            invalid = client.post(
                url, json={**payload, "permissions": ["billing.admin"]}
            )
            self.assertEqual(invalid.status_code, 400)
            self.assertNotIn(self.secret, invalid.text)
            self.assertEqual(client.post(url, json=payload).status_code, 204)
            replay = client.post(url, json=payload)
            self.assertEqual(replay.status_code, 400)
            self.assertNotIn(payload["token"], replay.text)
            self.assertEqual(replay.headers["cache-control"], "no-store")

    def test_unavailable_storage_returns_private_uncertain_result(self):
        app = FastAPI()
        self.login.install(app, "billing")
        self.service.install(app)
        code = self.service.invite("one", "Fixture")
        payload = dict(tenant="one", purpose="register", token=code, password=self.secret)
        url = "/api/v1/billing/auth/account/redeem"
        with TestClient(app) as client:
            with patch.object(self.service, "redeem", side_effect=OperationalError(
                "private", (), Exception("synthetic storage unavailable")
            )):
                reply = client.post(url, json=payload)
            self.assertEqual(reply.status_code, 503)
            self.assertEqual(reply.headers["cache-control"], "no-store")
            self.assertEqual(reply.json(), {"detail": "Account result unavailable"})
            self.assertNotIn(code, reply.text)
            self.assertNotIn(self.secret, reply.text)
            self.assertNotIn("private", reply.text)
            # The failed fixture operation did not consume the code; only an
            # explicitly chosen subsequent request can complete registration.
            self.assertEqual(client.post(url, json=payload).status_code, 204)
            self.assertEqual(client.post(url, json=payload).status_code, 400)
