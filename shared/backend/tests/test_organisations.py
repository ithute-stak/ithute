from time import time
from unittest import TestCase

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from ithute_shared import ProductSession, ProductAccess
from ithute_shared.login import ProductLogin
from ithute_shared.login.lifecycle import Lifecycle, initialize as install_tickets
from ithute_shared.login.organisations import Organisations, initialize
from ithute_shared.login.storage import deployment, metadata


class OrganisationTests(TestCase):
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
        initialize(engine, "billing")
        install_tickets(engine, "billing")
        self.directory = Organisations(engine, "billing")
        self.directory.create("one", "First company")
        self.directory.create("two", "Second company")

        async def verify(token):
            if token in {"one", "missing"}:
                return ProductSession(
                    "billing", "person", token, frozenset(), int(time()) + 60
                )

        self.login = ProductLogin(
            "billing", engine, legacy=verify, organisations=self.directory
        )
        self.app = FastAPI()
        self.login.install(self.app, "billing")
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)

    def profile(self, tenant, token):
        return self.client.get(
            f"/api/v1/billing/tenants/{tenant}/organisation",
            headers={"Authorization": "Bearer " + token},
        )

    def test_legacy_and_scope(self):
        self.assertEqual(self.profile("one", "one").json()["name"], "First company")
        denied = self.profile("two", "one")
        self.assertEqual(denied.status_code, 403)
        self.assertNotIn("Second company", denied.text)
        self.assertEqual(self.profile("missing", "missing").status_code, 401)
        self.directory.set_active("one", False)
        self.assertEqual(self.profile("one", "one").status_code, 401)
        with self.assertRaises(ValueError):
            Organisations(self.login.engine, "office")

    def test_suspend_invalidates_only_one_tenant(self):
        secret = "synthetic tenant example"
        tokens = {}
        for tenant in ("one", "two"):
            self.login.provision(
                tenant, "person", "user", ["billing.read"], password=secret
            )
            tokens[tenant] = self.login.local(tenant, "user", secret)["token"]
        lifecycle = Lifecycle(self.login)
        ticket = lifecycle.recover("one", "person")
        self.directory.set_active("one", False)
        self.assertIsNone(self.login.local("one", "user", secret))
        self.assertIsNone(self.login.resolve(tokens["one"]))
        self.assertEqual(self.profile("two", tokens["two"]).status_code, 200)
        with self.assertRaises(ValueError):
            lifecycle.invite("one", "other")
        self.directory.set_active("one", True)
        self.assertIsNone(self.login.resolve(tokens["one"]))
        with self.assertRaises(ValueError):
            lifecycle.redeem("one", "recover", ticket, secret)
        self.assertTrue(self.login.local("one", "user", secret))

    def test_direct_access_composition(self):
        app = FastAPI()
        ProductAccess("billing", self.login).install(app)
        path = "/api/v1/billing/tenants/one/organisation"
        with TestClient(app) as client:
            response = client.get(path, headers={"Authorization": "Bearer one"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["name"], "First company")
        self.assertEqual(
            sum(
                route.path.endswith("/{tenant_id}/organisation") for route in app.routes
            ),
            1,
        )
