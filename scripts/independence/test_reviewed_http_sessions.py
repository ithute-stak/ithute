"""Focused fixture-transport contract tests; not product/auth acceptance."""
from asyncio import sleep
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from scripts.independence.fixture_runtime import loopback
from scripts.independence.reviewed_http_sessions import ReviewedHttpSessions


class ReviewedHttpSessionTests(unittest.TestCase):
    def setUp(self):
        self.active = {}
        self.events = []
        self.signing_in = 0
        self.peak_signing_in = 0
        self.authority = SimpleNamespace(resolve=self.active.get)
        engine = SimpleNamespace(url=SimpleNamespace(host="127.0.0.1"))
        with patch("scripts.independence.reviewed_http_sessions.configured_fixture_login",
                   return_value=self.authority):
            self.sessions = ReviewedHttpSessions("fixture", engine, secured=False)
        self.app = FastAPI()
        root = "/api/v1/fixture"

        @self.app.post(root + "/auth/login")
        async def login(request: Request):
            payload = await request.json()
            assert payload == {"tenant": "synthetic", "username": "operator", "password": "fixture-only"}
            # Model the real endpoint's bounded admission while allowing
            # several independent authenticated sessions to operate together.
            if self.signing_in >= 2:
                return JSONResponse({"detail": "Sign-in busy"}, 429)
            self.signing_in += 1
            self.peak_signing_in = max(self.signing_in, self.peak_signing_in)
            try:
                await sleep(0.05)
                token = "fixture-" + str(len(self.events))
                self.active[token] = SimpleNamespace(product="fixture", tenant="synthetic", subject="operator-id", permissions=frozenset({"fixture.read"}))
                self.events.append("login")
                return {"token": token}
            finally:
                self.signing_in -= 1

        @self.app.get(root + "/session")
        async def session(request: Request):
            token = request.headers.get("Authorization", "").removeprefix("Bearer ")
            self.events.append("session")
            grant = self.active.get(token)
            if grant is None:
                return JSONResponse({"detail": "Synthetic revoked"}, 401)
            return {"product": grant.product, "tenant": grant.tenant, "subject": grant.subject, "permissions": sorted(grant.permissions)}

        @self.app.post(root + "/auth/logout")
        async def logout(request: Request):
            token = request.headers.get("Authorization", "").removeprefix("Bearer ")
            self.events.append("logout")
            assert token in self.active
            del self.active[token]
            return {"revoked": True}

    def acting(self, url):
        return self.sessions.acting(url, "synthetic", "operator-id", "operator", "fixture-only", ["fixture.read"])

    def test_real_loopback_sign_in_session_and_cleanup(self):
        with loopback(self.app) as origin:
            with self.acting(origin) as client:
                assert len(self.active) == 1
                assert client.headers["Authorization"].startswith("Bearer fixture-")
                assert client.trust_env is False
            self.assertEqual(self.events, ["login", "session", "logout", "session"])
            self.assertEqual(self.active, {})
            with self.assertRaisesRegex(RuntimeError, "synthetic failure"):
                with self.acting(origin):
                    raise RuntimeError("synthetic failure")
            self.assertEqual(self.events, ["login", "session", "logout", "session"] * 2)
            self.assertEqual(self.active, {})

    def test_four_distinct_sessions_can_rendezvous_after_bounded_login(self):
        ready = Barrier(4)
        finish = Barrier(4)
        with loopback(self.app) as origin:
            def run(_):
                with self.acting(origin) as client:
                    token = client.headers["Authorization"].removeprefix("Bearer ")
                    ready.wait(timeout=10)
                    self.assertEqual(len(self.active), 4)
                    self.assertEqual(client.get("/api/v1/fixture/session").status_code, 200)
                    finish.wait(timeout=10)
                    return token
            with ThreadPoolExecutor(max_workers=4) as pool:
                tokens = list(pool.map(run, range(4)))
        self.assertEqual(len(set(tokens)), 4)
        self.assertEqual(self.peak_signing_in, 1)
        self.assertEqual(self.events.count("login"), 4)
        self.assertEqual(self.events.count("logout"), 4)
        self.assertEqual(self.active, {})

    def test_refuses_non_disposable_origin_before_transport(self):
        for url in ("http://example.invalid:80", "https://127.0.0.1:1234",
                    "http://127.0.0.1:1234/other", "http://user@127.0.0.1:1234",
                    "http://127.0.0.1:1234?external=true"):
            with self.subTest(url=url), self.assertRaises(AssertionError):
                with self.acting(url):
                    self.fail("Out-of-scope origin was used")
        self.assertEqual(self.events, [])
