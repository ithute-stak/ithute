"""Product-factory lifecycle integration with disposable local data only."""

from secrets import token_urlsafe
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool

from ithute_identity import create_app
from ithute_shared.login import ProductLogin
from ithute_shared.login.lifecycle import Lifecycle, initialize, tickets
from ithute_shared.login.storage import accounts, deployment, metadata, sessions
from ithute_shared.security import ProductSecurity
from ithute_shared.security.storage import metadata as security_tables

ROOT = "/api/v1/identity"


class IndependentLifecycle(unittest.TestCase):
    def fixture(self, *, secured, secret=None):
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
            # Explicit test-only table setup. PostgreSQL append-only audit
            # triggers remain covered by the existing disposable cluster tests.
            security_tables.create_all(engine)
        login = ProductLogin(
            "identity",
            engine,
            security=(
                ProductSecurity("identity", engine, secret=secret) if secured else None
            ),
        )
        initialize(engine, "identity")
        return login, Lifecycle(login)

    def test_lifecycle_not_enabled_by_default_and_cannot_bind_another_verifier(self):
        login, lifecycle = self.fixture(secured=False)
        other, _ = self.fixture(secured=False)
        with TestClient(create_app(verify=login)) as client:
            self.assertNotIn("lifecycle", client.get(ROOT + "/auth/methods").json())
            self.assertEqual(
                client.post(ROOT + "/auth/account/redeem", json={}).status_code, 404
            )
        for verifier in (None, other):
            with self.assertRaisesRegex(ValueError, "Identity lifecycle"):
                create_app(verify=verifier, lifecycle=lifecycle)

    def test_complete_account_cycle_preserves_independent_permissions(self):
        for secured in (False, True):
            with self.subTest(secured=secured):
                login, lifecycle = self.fixture(secured=secured)
                tenant, foreign = "fixture-one", "fixture-two"
                password, separate, invited, replacement = (
                    token_urlsafe(24) for _ in range(4)
                )
                login.provision(
                    tenant,
                    "operator-subject",
                    "operator",
                    ["identity.read"],
                    password=password,
                )
                login.provision(
                    foreign,
                    "other-subject",
                    "operator",
                    ["identity.read"],
                    password=separate,
                )
                active, foreign_token = (
                    login.local(t, "operator", p)["token"]
                    for t, p in ((tenant, password), (foreign, separate))
                )
                with TestClient(
                    create_app(verify=login, lifecycle=lifecycle)
                ) as client:
                    methods = client.get(ROOT + "/auth/methods").json()
                    self.assertTrue(methods["local"] and methods["lifecycle"])
                    self.assertIs(methods["security"], secured)
                    self.assertFalse(methods["sso"])

                    def request(method, path, token=None, **kwargs):
                        headers = (
                            {}
                            if token is None
                            else {"Authorization": "Bearer " + token}
                        )
                        return client.request(
                            method, ROOT + path, headers=headers, **kwargs
                        )

                    def claim(purpose, ticket, secret):
                        body = dict(
                            tenant=tenant,
                            purpose=purpose,
                            token=ticket,
                            password=secret,
                        )
                        for invalid in (
                            {**body, "tenant": foreign},
                            {**body, "permissions": ["identity.manage"]},
                        ):
                            result = request(
                                "POST", "/auth/account/redeem", json=invalid
                            )
                            self.assertEqual(result.status_code, 400)
                            self.assertNotIn(ticket, result.text)
                            self.assertNotIn(secret, result.text)
                        result = request("POST", "/auth/account/redeem", json=body)
                        self.assertEqual(result.status_code, 204)
                        self.assertEqual(result.headers["cache-control"], "no-store")
                        self.assertEqual(
                            request(
                                "POST", "/auth/account/redeem", json=body
                            ).status_code,
                            400,
                        )
                        # There is no anonymous issue endpoint.
                        self.assertEqual(
                            request(
                                "POST", "/auth/account/invite", json=body
                            ).status_code,
                            404,
                        )

                    def sign_in(org, name, secret):
                        response = request(
                            "POST",
                            "/auth/login",
                            json=dict(tenant=org, username=name, password=secret),
                        )
                        self.assertEqual(response.status_code, 200)
                        token = response.json()["token"]
                        session = request("GET", "/session", token)
                        self.assertEqual(session.status_code, 200)
                        self.assertEqual(session.json()["tenant"], org)
                        return token, session.json()

                    ticket = lifecycle.invite(tenant, "newcomer")
                    claim("register", ticket, invited)
                    self.assertEqual(
                        login.resolve(active).permissions, {"identity.read"}
                    )
                    with login.engine.connect() as db:
                        self.assertEqual(len(db.execute(select(sessions)).all()), 2)
                        self.assertFalse(db.execute(select(tickets)).first())
                    new_token, grant = sign_in(tenant, "newcomer", invited)
                    self.assertEqual(grant["permissions"], [])
                    self.assertEqual(
                        request("POST", "/auth/logout", new_token).status_code, 200
                    )
                    self.assertIsNone(login.resolve(new_token))

                    # Recover the original local account; no grant is added
                    # and only its existing sessions become invalid.
                    initial = login.resolve(active)
                    claim(
                        "recover",
                        lifecycle.recover(tenant, "operator-subject"),
                        replacement,
                    )
                    self.assertIsNone(login.resolve(active))
                    self.assertEqual(
                        request("GET", "/session", active).status_code, 401
                    )
                    self.assertEqual(login.resolve(foreign_token).tenant, foreign)
                    self.assertEqual(
                        request(
                            "POST",
                            "/auth/login",
                            json=dict(
                                tenant=tenant, username="operator", password=password
                            ),
                        ).status_code,
                        401,
                    )
                    updated, grant = sign_in(tenant, "operator", replacement)
                    self.assertEqual(grant["subject"], initial.subject)
                    self.assertEqual(grant["permissions"], ["identity.read"])
                    self.assertEqual(
                        request("POST", "/auth/logout", updated).status_code, 200
                    )
                    self.assertIsNone(login.resolve(updated))
                    self.assertIsNotNone(login.resolve(foreign_token))
                    with login.engine.connect() as db:
                        self.assertEqual(len(db.execute(select(accounts)).all()), 3)
                        self.assertFalse(db.execute(select(tickets)).first())
                    self.assertEqual(
                        request("POST", "/auth/logout", foreign_token).status_code, 200
                    )

    def test_recovery_preserves_enrolled_factor_and_rejects_replayed_code(self):
        import pyotp

        tenant, subject, reference = "fixture-one", "fixture-operator", "local-factor"
        seed = pyotp.random_base32()
        provider = lambda t, s, r: (
            seed if (t, s, r) == (tenant, subject, reference) else None
        )
        login, lifecycle = self.fixture(secured=True, secret=provider)
        password, replacement = token_urlsafe(24), token_urlsafe(24)
        login.provision(
            tenant, subject, "operator", ["identity.read"], password=password
        )
        login.security.enroll(tenant, subject, reference)
        start = 1_800_000_000
        otp = pyotp.TOTP(seed)
        with patch("ithute_shared.security.time", return_value=start):
            old = login.local(tenant, "operator", password, code=otp.at(start))
        self.assertIsNotNone(old)
        with TestClient(create_app(verify=login, lifecycle=lifecycle)) as client:
            code = lifecycle.recover(tenant, subject)
            result = client.post(
                ROOT + "/auth/account/redeem",
                json=dict(
                    tenant=tenant, purpose="recover", token=code, password=replacement
                ),
            )
            self.assertEqual(result.status_code, 204)
            self.assertTrue(login.security.enrolled(tenant, subject))
            self.assertIsNone(login.resolve(old["token"]))
            fields = dict(tenant=tenant, username="operator", password=replacement)
            with patch("ithute_shared.security.time", return_value=start):
                for data in (fields, {**fields, "code": otp.at(start)}):
                    self.assertEqual(
                        client.post(ROOT + "/auth/login", json=data).status_code, 401
                    )
            with patch("ithute_shared.security.time", return_value=start + 30):
                valid = client.post(
                    ROOT + "/auth/login", json={**fields, "code": otp.at(start + 30)}
                )
                self.assertEqual(valid.status_code, 200)
                token = valid.json()["token"]
                self.assertEqual(login.resolve(token).permissions, {"identity.read"})
                self.assertEqual(
                    client.post(
                        ROOT + "/auth/logout",
                        headers={"Authorization": "Bearer " + token},
                    ).status_code,
                    200,
                )
                self.assertIsNone(login.resolve(token))
