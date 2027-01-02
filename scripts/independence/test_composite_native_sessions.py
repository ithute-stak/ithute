"""Pure negative cases for the native fixture protocol, not runtime evidence."""
from types import SimpleNamespace
import unittest

from composite_native_sessions import NativeRestoredSessions, require_loopback_origin


class Reply:
    def __init__(self, status_code, data=None):
        self.status_code, self.data = status_code, data
        self.headers = {"Cache-Control": "private, no-store"}

    def json(self):
        return self.data


class Protocol:
    """Synthetic client contract; hosted tests use actual product HTTP."""
    def __init__(self, actor, secured):
        self.actor = actor
        self.secured = secured
        self.tokens = {actor.token}
        self.calls = []
        self.keep_old = False
        self.wrong_grant = False
        self.wrong_session = False
        self.allow_replay = False

    def resolve(self, token):
        if token not in self.tokens:
            return None
        return SimpleNamespace(product="billing", tenant=self.actor.tenant,
            subject="different" if self.wrong_grant else self.actor.subject,
            permissions=self.actor.rights, expires_at=1234567890)

    def post(self, path, *, json=None, headers=None):
        self.calls.append((path, json, headers))
        if path.endswith("/auth/logout"):
            token = headers["Authorization"].removeprefix("Bearer ")
            if token not in self.tokens:
                return Reply(401)
            if not self.keep_old:
                self.tokens.remove(token)
            return Reply(200, {"revoked": True})
        assert path == "/api/v1/billing/auth/login"
        assert json["username"] == self.actor.username and json["tenant"] == self.actor.tenant
        assert json["password"] == self.actor.password
        if self.secured and json.get("code") != "fixture-code":
            return Reply(401)
        if "new-fixture" in self.tokens and not self.allow_replay:
            return Reply(401)
        self.tokens.add("new-fixture")
        return Reply(200, {"token": "new-fixture", "expires_at": 1234567890})

    def get(self, path, *, headers):
        self.calls.append((path, None, headers))
        assert path == "/api/v1/billing/session"
        token = headers["Authorization"].removeprefix("Bearer ")
        if token not in self.tokens:
            return Reply(401)
        return Reply(200, {"product": "billing", "tenant": self.actor.tenant,
            "subject": self.actor.subject, "expires_at": 1234567890,
            "permissions": [] if self.wrong_session else sorted(self.actor.rights)})


class CompositeNativeProtocol(unittest.TestCase):
    def fixture(self, secured):
        actor = SimpleNamespace(tenant="tenant-a", subject="actor-a",
            username="fixture-reviewer", password="synthetic-not-a-credential",
            rights=frozenset({"billing.read", "billing.manage"}), token="old-fixture")
        service = Protocol(actor, secured)
        events = []
        session = NativeRestoredSessions("billing", service, service.resolve,
                                         lambda _actor, name: events.append(name))
        return actor, service, events, session

    def test_exact_native_lifecycle_with_and_without_factor(self):
        for secured in (False, True):
            with self.subTest(secured=secured):
                actor, service, events, session = self.fixture(secured)
                session.logout(actor)
                self.assertEqual(session.sign_in(actor, code="fixture-code" if secured else None),
                                 "new-fixture")
                self.assertIsNone(service.resolve("old-fixture"))
                self.assertIsNotNone(service.resolve(actor.token))
                session.logout(actor)
                self.assertEqual(service.tokens, set())
                self.assertEqual(events, ["session.logout", "login.password"]
                    + (["factor.failed"] if secured else []) + ["session.logout"])
                calls = [path for path, _, _ in service.calls]
                self.assertEqual(calls.count("/api/v1/billing/auth/login"), 3 if secured else 1)
                self.assertEqual(calls.count("/api/v1/billing/auth/logout"), 2)
                self.assertEqual(calls.count("/api/v1/billing/session"), 3)

    def test_secondary_native_session_retires_without_revoking_primary(self):
        # The helper accepts a second correctly scoped session on an actor
        # with a live primary; independent logout must not revoke the first.
        from copy import copy
        for secured in (False, True):
            actor, service, events, session = self.fixture(secured)
            secondary = copy(actor)
            session.sign_in(secondary, code="fixture-code" if secured else None)
            self.assertEqual(actor.token, "old-fixture")
            self.assertNotEqual(actor.token, secondary.token)
            self.assertIsNotNone(service.resolve(actor.token))
            session.logout(secondary)
            self.assertIsNotNone(service.resolve(actor.token))
            self.assertIsNone(service.resolve(secondary.token))
            session.logout(actor)
            self.assertEqual(service.tokens, set())
            self.assertEqual(events, ["login.password"]+ (["factor.failed"] if secured else [])
                             + ["session.logout", "session.logout"])

    def test_rejected_retirement_replay_and_scope_mismatch(self):
        for error in ("keep_old", "wrong_grant", "wrong_session", "allow_replay"):
            with self.subTest(error=error):
                actor, service, _, session = self.fixture(True)
                setattr(service, error, True)
                if error == "keep_old":
                    with self.assertRaises(AssertionError):
                        session.logout(actor)
                else:
                    session.logout(actor)
                    with self.assertRaises(AssertionError):
                        session.sign_in(actor, code="fixture-code")

    def test_real_loopback_transport_and_exact_native_response(self):
        # This exercises the helper over a real socket, including the real
        # HTTP response/header representation. The synthetic service is
        # deliberately not an authentication implementation and is not
        # installed-product evidence.
        from fastapi import FastAPI, Request
        from fastapi.responses import JSONResponse
        from httpx import Client
        from fixture_runtime import loopback

        for secured in (False, True):
            with self.subTest(secured=secured):
                actor, protocol, events, _ = self.fixture(secured)
                app = FastAPI()
                root = "/api/v1/billing"
                def wire(reply):
                    return JSONResponse(reply.data, status_code=reply.status_code,
                                        headers=reply.headers)

                @app.post(root + "/auth/login")
                async def login(request: Request):
                    return wire(protocol.post(root + "/auth/login", json=await request.json()))

                @app.post(root + "/auth/logout")
                async def logout(request: Request):
                    return wire(protocol.post(root + "/auth/logout",
                        headers={"Authorization": request.headers["authorization"]}))

                @app.get(root + "/session")
                async def session(request: Request):
                    return wire(protocol.get(root + "/session",
                        headers={"Authorization": request.headers["authorization"]}))

                with loopback(app) as origin:
                    require_loopback_origin(origin)
                    with Client(base_url=origin, trust_env=False, timeout=10,
                                follow_redirects=False) as client:
                        native = NativeRestoredSessions("billing", client, protocol.resolve,
                            lambda _actor, name: events.append(name))
                        native.logout(actor)
                        native.sign_in(actor, code="fixture-code" if secured else None)
                        native.logout(actor)
                    self.assertEqual(protocol.tokens, set())
                    self.assertEqual(events, ["session.logout", "login.password"]
                        + (["factor.failed"] if secured else []) + ["session.logout"])

    def test_only_numeric_loopback_origin(self):
        require_loopback_origin("http://127.0.0.1:45678")
        for url in ("https://127.0.0.1:45678", "http://localhost:45678",
                    "http://127.0.0.1", "http://127.0.0.1:45678/",
                    "http://127.0.0.1:45678?x=1", "http://127.0.0.1:45678#fragment",
                    "http://name@127.0.0.1:45678", "http://192.0.2.1:45678"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                require_loopback_origin(url)


if __name__ == "__main__":
    unittest.main()
