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
