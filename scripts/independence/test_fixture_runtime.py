"""Synthetic real HTTPS and common-fixture contract, without product packages."""
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
from pathlib import Path
import subprocess
import sys
import unittest

from scripts.independence.fixture_runtime import elapsed, sample, summarize, tls_loopback_client


class FixtureRuntimeTests(unittest.TestCase):
    def test_sampling_preserves_existing_per_lane_cardinality_and_metrics(self):
        calls = [0] * 4

        def read(lane):
            calls[lane] += 1
            return lane + 1

        serial, parallel = sample(read)
        self.assertEqual(calls, [41, 11, 11, 11])
        self.assertEqual(serial, [1] * 30)
        self.assertEqual(parallel, [1] * 10 + [2] * 10 + [3] * 10 + [4] * 10)
        self.assertEqual(summarize(parallel), {"count": 40, "median_ms": 2.5,
                                              "p95_ms": 4, "max_ms": 4})
        self.assertGreaterEqual(elapsed(perf_counter()), 0)

    def test_real_https_survives_sealed_numeric_loopback_guard(self):
        # An audit hook cannot be removed. Run the actual TLS smoke in a
        # separate isolated interpreter, just as the installed capsule does.
        root = Path(__file__).resolve().parents[2]
        code = '''
import socket
import sys
sys.path.insert(0, sys.argv[1])
from fastapi import FastAPI
from scripts.independence.fixture_runtime import tls_loopback_client
from scripts.independence.offline_operator_capsule import restrict_network
sys.addaudithook(restrict_network)
app = FastAPI()
app.get("/check")(lambda: {"ok": True})
with tls_loopback_client(app) as client:
    assert client.get("/check").json() == {"ok": True}
try:
    socket.getaddrinfo("unresolved-fixture.invalid", 443)
except RuntimeError as exc:
    assert "numeric loopback" in str(exc)
else:
    raise AssertionError("Non-loopback lookup was not refused")
'''
        subprocess.run([sys.executable, "-I", "-c", code, str(root)],
                       check=True, timeout=30)

    def test_real_https_secure_cookie_trust_and_independent_clients(self):
        from fastapi import FastAPI, Request, Response
        from httpx import Client, ConnectError

        app = FastAPI()
        cookie = "__Host-ithute-fixture"

        @app.post("/login")
        def login(response: Response):
            response.set_cookie(cookie, "disposable", secure=True, httponly=True,
                                samesite="lax", path="/")
            return {"ok": True}

        @app.get("/session")
        def session(request: Request):
            return {"signed_in": request.cookies.get(cookie) == "disposable",
                    "scheme": request.url.scheme}

        @app.delete("/session")
        def logout(response: Response):
            response.delete_cookie(cookie, secure=True, httponly=True)
            return {"ok": True}

        with tls_loopback_client(app) as primary, tls_loopback_client(app) as foreign:
            self.assertEqual(primary.base_url.scheme, "https")
            self.assertEqual(primary.get("/session").json(), {"signed_in": False, "scheme": "https"})
            self.assertEqual(foreign.get("/session").json(), {"signed_in": False, "scheme": "https"})
            # Certificate verification is real: an unrelated configured
            # trust store cannot connect, and HTTP is never substituted.
            with Client(trust_env=False, timeout=5) as untrusted:
                with self.assertRaises(ConnectError):
                    untrusted.get(primary.base_url.join("/session"))
            result = primary.post("/login")
            self.assertEqual(result.status_code, 200)
            for flag in ("Secure", "HttpOnly", "SameSite=lax"):
                self.assertIn(flag, result.headers["set-cookie"])
            self.assertEqual(primary.cookies[cookie], "disposable")

            def states(client):
                return [client.get("/session").json() for _ in range(3)]

            with ThreadPoolExecutor(max_workers=2) as executor:
                own, other = executor.map(states, (primary, foreign))
            self.assertEqual(own, [{"signed_in": True, "scheme": "https"}] * 3)
            self.assertEqual(other, [{"signed_in": False, "scheme": "https"}] * 3)
            self.assertEqual(primary.delete("/session").status_code, 200)
            self.assertEqual(primary.get("/session").json(), {"signed_in": False, "scheme": "https"})


if __name__ == "__main__":
    unittest.main()
