from unittest import TestCase

from fastapi import FastAPI
from sqlalchemy import create_engine
from ithute_shared.settings import ProductSettings
from ithute_shared.login.storage import metadata, deployment
from ithute_shared.login.lifecycle import initialize


class SettingsTests(TestCase):
    def test_isolated_overrides_and_frozen_defaults(self):
        values = {
            "ITHUTE_OFFICE_PRODUCT_SESSION_SECONDS": "600",
            "ITHUTE_MAIL_OPERATIONS_PRODUCT_SECURITY": "true",
            "ITHUTE_OPERATIONS_PRODUCT_SSO": "true",
            "DATABASE_URL": "ignored",
            "SSO": "true",
        }
        office = ProductSettings.load("office", values)
        self.assertEqual(office.session_seconds, 600)
        self.assertFalse(office.security or office.sso)
        self.assertTrue(ProductSettings.load("mail_operations", values).security)
        self.assertFalse(ProductSettings.load("operations", values).security)
        self.assertTrue(ProductSettings.load("operations", values).sso)
        self.assertEqual(
            ProductSettings.load("billing", values), ProductSettings("billing")
        )
        with self.assertRaises(AttributeError):
            office.sso = True

    def test_invalid_and_missing_settings_fail_before_connection(self):
        for key, value in [
            ("SESSION_SECONDS", "59"),
            ("TICKET_SECONDS", "3601"),
            ("SSO", "yes"),
            ("TOKEN", "synthetic-only"),
        ]:
            with self.assertRaises(ValueError) as error:
                ProductSettings.load("office", {"ITHUTE_OFFICE_PRODUCT_" + key: value})
            self.assertNotIn(value, str(error.exception))
        with self.assertRaises(ValueError):
            ProductSettings("office", security=True).login(None)
        with self.assertRaises(ValueError):
            ProductSettings("office").login(None, identity=object())

    def test_explicit_install_only_for_bound_login(self):
        engine = create_engine(
            "sqlite://",
            execution_options={"schema_translate_map": {"product_login": None}},
        )
        self.addCleanup(engine.dispose)
        metadata.create_all(engine)
        with engine.begin() as db:
            db.execute(deployment.insert().values(product="billing"))
        settings = ProductSettings(
            "billing", account_tickets=True, session_seconds=120, ticket_seconds=300
        )
        login = settings.login(engine)
        app = FastAPI()
        login.install(app, "billing")
        self.assertEqual(login.ttl, 120)
        with self.assertRaises(ValueError):
            settings.install_accounts(app, login)
        initialize(engine, "billing")
        with self.assertRaises(ValueError):
            settings.install_accounts(FastAPI(), login)
        with self.assertRaises(ValueError):
            ProductSettings("office").login(engine)
        self.assertEqual(settings.install_accounts(app, login).lifetime, 300)

    def test_explicit_local_only_file_policy_and_compatibility(self):
        import json
        from hashlib import sha256
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from time import time
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from sqlalchemy.pool import StaticPool
        from ithute_shared.product_access import ProductSession

        engine = create_engine(
            "sqlite://", poolclass=StaticPool,
            connect_args={"check_same_thread": False},
            execution_options={"schema_translate_map": {"product_login": None}},
        )
        self.addCleanup(engine.dispose)
        metadata.create_all(engine)
        with engine.begin() as db:
            db.execute(deployment.insert().values(product="billing"))
        values = {
            "ITHUTE_BILLING_PRODUCT_LEGACY_SESSIONS_FILE": "false",
            "ITHUTE_OFFICE_PRODUCT_LEGACY_SESSIONS_FILE": "not-billing",
        }
        settings = ProductSettings.load("billing", values)
        self.assertFalse(settings.legacy_sessions_file)
        self.assertTrue(ProductSettings("billing").legacy_sessions_file)
        with self.assertRaises(ValueError):
            ProductSettings.load("billing", {**values, "ITHUTE_BILLING_PRODUCT_LEGACY_SESSIONS_FILE": "0"})
        with self.assertRaises(ValueError):
            ProductSettings("billing", legacy_sessions_file=1)
        from ithute_shared.login import ProductLogin
        with self.assertRaises(ValueError):
            ProductLogin("billing", engine, legacy_sessions_file="false")

        token = "billing." + "x" * 40
        headers = {"Authorization": "Bearer " + token}
        grant = ProductSession("billing", "legacy-subject", "synthetic", frozenset(), int(time())+300)
        path = "/api/v1/billing/session"
        with TemporaryDirectory() as directory:
            file = Path(directory) / "sessions.json"
            file.write_text(json.dumps([{
                "product": grant.product, "tenant": grant.tenant, "subject": grant.subject,
                "permissions": [], "expires_at": grant.expires_at, "active": True,
                "token_sha256": sha256(token.encode("ascii")).hexdigest(),
            }]))
            with patch.dict("os.environ", {"ITHUTE_BILLING_SESSIONS_FILE": str(file)}):
                for login in (ProductLogin("billing", engine), ProductSettings("billing").login(engine)):
                    app = FastAPI()
                    login.install(app, "billing")
                    with TestClient(app) as client:
                        self.assertEqual(client.get(path, headers=headers).status_code, 200)
                strict = settings.login(engine)
                app = FastAPI()
                strict.install(app, "billing")
                with TestClient(app) as client:
                    self.assertEqual(client.get(path, headers=headers).status_code, 401)
                    file.write_text("invalid synthetic file")
                    self.assertEqual(client.get(path, headers=headers).status_code, 401)
                # Explicit legacy adapters are not the ambient file fallback.
                seen = []
                async def explicit(value):
                    seen.append(value)
                    return grant if value == token else None
                app = FastAPI()
                settings.login(engine, legacy=explicit).install(app, "billing")
                with TestClient(app) as client:
                    self.assertEqual(client.get(path, headers=headers).status_code, 200)
                self.assertEqual(seen, [token])
