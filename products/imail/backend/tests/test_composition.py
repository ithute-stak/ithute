"""Exercise dedicated iMail with only package dependencies installed."""

import base64
import os
import unittest
from contextlib import asynccontextmanager
from dataclasses import fields, replace
from unittest.mock import Mock, patch

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from ithute_imail import HostedConfig, ServiceConfig, create_service
from ithute_imail.composition import MailBackend, MailRouters
from ithute_imail.runtime import MailEvents
from ithute_imail.standalone.runtime import Config


def empty_response():
    return {}


class CompositionTests(unittest.TestCase):
    def setUp(self):
        self.env = {
            "IMAIL_IMAP_HOST": "imap.example.test",
            "IMAIL_SMTP_HOST": "smtp.example.test",
            "IMAIL_SESSION_KEY": base64.urlsafe_b64encode(os.urandom(32)).decode(),
            "IMAIL_REDIS_URL": "redis://:disposable@cache/1",
            "IMAIL_DATABASE_URL": "postgresql+psycopg://mail:disposable@pg/mail?sslmode=require",
            "DATABASE_URL": "postgresql://platform@pg/platform",
        }

    def test_explicit_configuration_does_not_read_global_defaults(self):
        with patch.dict(os.environ, {"IMAIL_SMTP_PORT": "42"}):
            config = ServiceConfig.from_env(self.env)
        self.assertIs(Config, HostedConfig)
        self.assertEqual(config.mail.webmail_smtp_port, 587)
        self.assertEqual(config.database_url, self.env["IMAIL_DATABASE_URL"])
        self.assertNotIn("disposable", repr(config))
        self.assertNotIn(self.env["IMAIL_SESSION_KEY"], repr(config))

    def test_dedicated_service_cannot_fall_back_to_host_database(self):
        del self.env["IMAIL_DATABASE_URL"]
        providers = Mock()
        with (
            patch.dict(os.environ, self.env, clear=True),
            self.assertRaisesRegex(RuntimeError, "IMAIL_DATABASE_URL"),
        ):
            create_service(providers, configure_security=Mock())
        providers.assert_not_called()
        self.assertEqual(HostedConfig.from_env(self.env).webmail_imap_port, 993)

    def test_rejects_same_database_and_ambiguous_targets(self):
        for url in (
            "postgresql://mail@pg/%70latform",
            "postgresql://mail@pg/",
            "postgresql://mail@pg/mail?dbname=platform",
            "sqlite:///local.db",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                ServiceConfig.from_env(dict(self.env, IMAIL_DATABASE_URL=url))

    def test_explicit_accounting_database_collision_stops_before_provider_setup(self):
        # Same database even if user/driver/host or encoding differs. The
        # existing conservative platform comparison already uses this policy.
        for url in (
            "postgresql://different-user@pg/mail",
            "postgresql+psycopg://different-user@other/%6dail",
        ):
            with self.subTest(url=url):
                providers, security = Mock(), Mock()
                with (
                    patch.dict(os.environ, dict(self.env, ACCOUNTING_DATABASE_URL=url), clear=True),
                    self.assertRaisesRegex(ValueError, "separate PostgreSQL database") as error,
                ):
                    create_service(providers, configure_security=security)
                providers.assert_not_called()
                security.assert_not_called()
                self.assertNotIn("different-user", str(error.exception))

        # Valid isolated settings do not become a fallback or inherit either
        # credentials or other configuration. Explicitly reload a second kit.
        distinct = dict(self.env, ACCOUNTING_DATABASE_URL="postgresql://other@pg/books")
        first = ServiceConfig.from_env(distinct)
        second = ServiceConfig.from_env(dict(distinct, IMAIL_LOGIN_MAX_ATTEMPTS="8"))
        self.assertEqual(first.database_url, second.database_url)
        self.assertEqual(first.mail.webmail_login_max_attempts, 5)
        self.assertEqual(second.mail.webmail_login_max_attempts, 8)
        with self.assertRaisesRegex(RuntimeError, "IMAIL_DATABASE_URL"):
            ServiceConfig.from_env({key: value for key, value in distinct.items()
                                    if key != "IMAIL_DATABASE_URL"})

    def test_configuration_is_per_instance(self):
        custom = dict(
            self.env, IMAIL_LOGIN_MAX_ATTEMPTS="8", IMAIL_TRANSPORT_TIMEOUT_SECONDS="7"
        )
        first = HostedConfig.from_env(custom)
        self.assertEqual(first.webmail_login_max_attempts, 8)
        self.assertEqual(first.webmail_transport_timeout_seconds, 7)
        self.assertEqual(HostedConfig.from_env(self.env).webmail_login_max_attempts, 5)
        for key, value in (
            ("IMAP_PORT", "65536"),
            ("SMTP_PORT", "x"),
            ("LOGIN_WINDOW_SECONDS", "0"),
        ):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                HostedConfig.from_env({**self.env, "IMAIL_" + key: value})

    def routers(self):
        groups = {}
        for item in fields(MailRouters):
            if item.name == "office_cloud":
                continue
            router = APIRouter()
            router.add_api_route("/webmail/" + item.name, empty_response)
            groups[item.name] = router
        return MailRouters(**groups)

    def test_missing_core_routes_fail_before_serving(self):
        with self.assertRaisesRegex(ValueError, "webmail_events"):
            replace(self.routers(), webmail_events=APIRouter())

    def test_independent_lifecycle_security_and_events(self):
        log = []
        publish = Mock()
        config = ServiceConfig.from_env(self.env)

        @asynccontextmanager
        async def services(app):
            log.append("open")
            try:
                yield
            finally:
                log.append("close")

        def scheduler():
            log.append("start")
            return lambda: log.append("stop")

        def providers(settings):
            self.assertIs(settings, config)
            routers = self.routers()
            routers.webmail.add_api_route("/webmail/send", empty_response, methods=["POST"])
            return MailBackend(
                routers=routers,
                services=services,
                start_scheduler=scheduler,
                events=MailEvents(
                    "mail", lambda request, token: ("selected", token), publish
                ),
            )

        def security(app):
            @app.middleware("http")
            async def guard(request, call_next):
                if "mail" not in request.cookies:
                    return JSONResponse({}, status_code=403)
                return await call_next(request)

        app = create_service(providers, config=config, configure_security=security)
        self.assertEqual(log, [])
        with TestClient(app) as client:
            self.assertEqual(client.post("/api/v1/webmail/send").status_code, 403)
            publish.assert_not_called()
            client.cookies.set("mail", "test")
            self.assertEqual(client.post("/api/v1/webmail/send").status_code, 200)
            self.assertEqual(publish.call_args.args[0], "selected")
            self.assertEqual(
                client.get("/api/v1/webmail/webmail_events").status_code, 200
            )
        self.assertEqual(log, ["open", "start", "stop", "close"])

    def test_explicit_optional_office_configuration_is_not_inherited_across_restarts(self):
        # The separate restored PostgreSQL gate checks the same loader and
        # retained mailbox/queue scope. This is the configuration/composition
        # boundary only: a simulated read-only adapter, never actual Office,
        # SMTP, Redis or external transport.
        log, selected = [], []
        publish = Mock(side_effect=AssertionError("Configuration read dispatched an event"))

        @asynccontextmanager
        async def services(app):
            log.append("open")
            try:
                yield
            finally:
                log.append("close")

        def scheduler():
            log.append("start")
            return lambda: log.append("stop")

        values = dict(self.env, ACCOUNTING_DATABASE_URL="postgresql://other@pg/books")
        for enabled, port in ((False, 1993), (True, 2993), (False, 3993)):
            with self.subTest(enabled=enabled, port=port):
                expected = ServiceConfig.from_env(dict(values, IMAIL_IMAP_PORT=str(port)))

                def providers(settings):
                    self.assertEqual(settings, expected)
                    selected.append(settings)
                    routers = self.routers()
                    routers.webmail.add_api_route(
                        "/webmail/configuration-fixture",
                        lambda: {"imap_port": settings.mail.webmail_imap_port},
                    )
                    if enabled:
                        office = APIRouter()
                        office.add_api_route(
                            "/webmail/office-configuration-fixture",
                            lambda: {"adapter": "synthetic-read-only"},
                        )
                        routers = replace(routers, office_cloud=office)
                    return MailBackend(
                        routers=routers, services=services, start_scheduler=scheduler,
                        events=MailEvents("mail", lambda request, token: None, publish),
                    )

                # The factory must resolve only the clean supplied settings,
                # not some prior application's optional router or host defaults.
                with patch.dict(os.environ, dict(values, IMAIL_IMAP_PORT=str(port)), clear=True):
                    app = create_service(providers, configure_security=lambda app: None)
                with TestClient(app) as client:
                    core = client.get("/api/v1/webmail/configuration-fixture")
                    self.assertEqual((core.status_code, core.json()),
                                     (200, {"imap_port": port}))
                    optional = client.get("/api/v1/webmail/office-configuration-fixture")
                    self.assertEqual(optional.status_code, 200 if enabled else 404)
                    if enabled:
                        self.assertEqual(optional.json(), {"adapter": "synthetic-read-only"})

        self.assertEqual([value.mail.webmail_imap_port for value in selected],
                         [1993, 2993, 3993])
        self.assertEqual({value.database_url for value in selected},
                         {values["IMAIL_DATABASE_URL"]})
        self.assertEqual(log, ["open", "start", "stop", "close"] * 3)
        publish.assert_not_called()
