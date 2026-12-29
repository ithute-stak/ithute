from unittest import TestCase

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool

from ithute_shared import ProductAccess
from ithute_shared.login import ProductLogin
from ithute_shared.login.storage import deployment, metadata
from ithute_shared.security import ProductSecurity
from ithute_shared.security.storage import events, metadata as guard


class OtherSessionsTests(TestCase):
    def login(self, secured=True, enabled=True):
        engine = create_engine(
            "sqlite://",
            poolclass=StaticPool,
            connect_args={"check_same_thread": False},
            execution_options={"schema_translate_map": {"product_login": None}},
        )
        self.addCleanup(engine.dispose)
        metadata.create_all(engine)
        with engine.begin() as db:
            db.execute(deployment.insert().values(product="identity"))
        if secured:
            guard.create_all(engine)
        policy = ProductSecurity("identity", engine) if secured else None
        login = ProductLogin("identity", engine, security=policy)
        app = FastAPI()
        ProductAccess("identity", login, review_other_sessions=enabled).install(app)
        self.client = self.enterContext(TestClient(app))
        self.path = "/api/v1/identity/tenants/red/security/"
        self.password = "synthetic fixture only"
        for tenant in ("red", "blue"):
            login.provision(tenant, "member", "username", [], password=self.password)
        self.store = login
        self.client.headers["authorization"] = "Bearer " + self.issue("red")

    def issue(self, tenant):
        return self.store.local(tenant, "username", self.password)["token"]

    def test_only_enabled_with_security_and_product_opt_in(self):
        for secured, enabled in ((True, False), (False, True)):
            self.login(secured, enabled)
            self.assertEqual(
                self.client.post(self.path + "sign-out-others", json={}).status_code,
                404,
            )

    def test_only_the_reviewed_active_set_can_be_signed_out(self):
        self.login()
        other = self.issue("blue")
        first = self.issue("red")
        path = self.path + "sign-out-others"
        rows = self.client.get(self.path + "sessions").json()
        current = next(x["id"] for x in rows if x["current"])
        key = next(x["id"] for x in rows if not x["current"])

        def end(ids):
            return self.client.post(path, json={"sessions": ids})

        for ids in ([], [key, key], [None], [1], [key] * 257):
            self.assertEqual(end(ids).status_code, 422)
        self.assertEqual(end([current]).status_code, 409)
        self.assertEqual(
            self.client.post(
                path.replace("/red/", "/blue/"), json={"sessions": [key]}
            ).status_code,
            403,
        )
        second = self.issue("red")
        self.assertEqual(end([key]).status_code, 409)
        self.assertIsNotNone(self.store.resolve(first))
        rows = self.client.get(self.path + "sessions").json()
        reviewed = sorted(x["id"] for x in rows if not x["current"])
        self.assertEqual(len(reviewed), 2)
        result = end(reviewed)
        self.assertEqual(
            result.json(), {"product": "identity", "tenant": "red", "revoked": reviewed}
        )
        self.assertIn("no-store", result.headers["cache-control"])
        self.assertEqual(end(reviewed).status_code, 409)
        self.assertIsNone(self.store.resolve(first))
        self.assertIsNone(self.store.resolve(second))
        self.assertIsNotNone(self.store.resolve(other))
        self.assertEqual(
            [x["id"] for x in self.client.get(self.path + "sessions").json()], [current]
        )
        with self.store.engine.connect() as db:
            audit = db.scalars(
                select(events.c.reference).where(
                    events.c.tenant == "red",
                    events.c.action == "session.revoked",
                    events.c.actor == "member",
                )
            )
            self.assertEqual(sorted(audit), reviewed)
