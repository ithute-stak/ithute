from time import time
from unittest import TestCase

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from ithute_shared import ProductAccess, ProductSession
from ithute_shared.login import ProductLogin
from ithute_shared.login.lifecycle import Lifecycle, initialize
from ithute_shared.login.storage import deployment, metadata


class AccountProfileTests(TestCase):
    def test_profile_is_local_private_and_revocable(self):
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

        async def legacy(token):
            if token == "existing":
                return ProductSession(
                    "identity", "member", "org", frozenset(), int(time()) + 60
                )

        login = ProductLogin("identity", engine, legacy=legacy)
        app = FastAPI()
        ProductAccess("identity", login).install(app)
        password = "my synthetic password"
        login.provision(
            "org", "member", "private-name", ["profile.read"], password=password
        )
        token = login.local("org", "private-name", password)["token"]
        path = "/api/v1/identity/tenants/org/account"
        headers = {"Authorization": "Bearer " + token}
        with TestClient(app) as client:
            self.assertEqual(client.get(path).status_code, 401)
            self.assertEqual(
                client.get(
                    path, headers={"Authorization": "Bearer existing"}
                ).status_code,
                403,
            )
            self.assertEqual(
                client.get(
                    path.replace("/org/", "/other/"), headers=headers
                ).status_code,
                403,
            )
            result = client.get(path, headers=headers)
            self.assertEqual(result.status_code, 200)
            self.assertIn("no-store", result.headers["cache-control"])
            self.assertEqual(
                result.json(),
                {
                    "version": 1,
                    "product": "identity",
                    "tenant": "org",
                    "subject": "member",
                    "method": "password",
                    "password_enabled": True,
                    "sso_enabled": False,
                    "mfa_enrolled": False,
                    "organisation_enabled": False,
                    "recovery_enabled": False,
                },
            )
            for private in [token, password, "private-name"]:
                self.assertNotIn(private, result.text)
        initialize(engine, "identity")
        Lifecycle(login).install(app)
        with TestClient(app) as client:
            self.assertTrue(
                client.get(path, headers=headers).json()["recovery_enabled"]
            )
            login.logout(token)
            self.assertEqual(client.get(path, headers=headers).status_code, 401)
