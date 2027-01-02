"""Disposable real HTTP sessions for native operator acceptance only.

Optional local MFA state and seeds are synthetic, in-memory or in the
explicitly initialized disposable authority store. No provider or live URL.
"""
from contextlib import contextmanager
from threading import Lock
from time import time
from unittest.mock import patch
from urllib.parse import urlsplit

from httpx import Client

from .fixture_login import configured_fixture_login


class ReviewedHttpSessions:
    def __init__(self, product, engine, *, secured):
        assert engine.url.host == "127.0.0.1"
        self.product = product
        self.root = "/api/v1/" + product
        self.secured = secured
        self.factors = {}
        self.checked = set()
        self.lock = Lock()
        self.instant = int(time()) // 30 * 30 - 1800
        security = None
        if secured:
            from ithute_shared.security import ProductSecurity, initialize
            initialize(engine, product)
            security = ProductSecurity(product, engine, secret=lambda tenant, actor, ref:
                self.factors.get((tenant, actor)) if ref == "fixture-factor" else None)
        self.login = configured_fixture_login(product, engine, security=security)

    def enroll(self, tenant, subject):
        if self.secured:
            import pyotp
            key = (str(tenant), str(subject))
            self.factors[key] = pyotp.random_base32()
            self.login.security.enroll(*key, "fixture-factor")

    @contextmanager
    def acting(self, origin, tenant, subject, username, password, permissions):
        parsed = urlsplit(origin)
        assert (parsed.scheme, parsed.hostname) == ("http", "127.0.0.1")
        assert parsed.port and not parsed.username and not parsed.password
        assert not parsed.path and not parsed.query and not parsed.fragment
        key = (str(tenant), str(subject))
        payload = {"tenant": key[0], "username": username, "password": password}
        url = self.root + "/auth/login"
        with Client(base_url=origin, trust_env=False, timeout=10, follow_redirects=False) as client:
            # Establish each independent session before simultaneous product
            # requests. The real login endpoint admits only two simultaneous
            # password verifications; contention there tests admission rather
            # than the product replay. Keep that limit and all MFA checks.
            # The lock covers only sign-in, never the authenticated operation.
            with self.lock:
                if self.secured:
                    import pyotp
                    self.instant += 30
                    with patch("ithute_shared.security.time", return_value=self.instant):
                        first = key not in self.checked
                        if first:
                            assert client.post(url, json=payload).status_code == 401
                        body = dict(payload, code=pyotp.TOTP(self.factors[key]).at(self.instant))
                        response = client.post(url, json=body)
                        assert response.status_code == 200, response.status_code
                        if first:
                            assert client.post(url, json=body).status_code == 401
                            self.checked.add(key)
                else:
                    response = client.post(url, json=payload)
                    assert response.status_code == 200, response.status_code
            token = response.json()["token"]
            client.headers["Authorization"] = "Bearer " + token
            try:
                grant = self.login.resolve(token)
                assert grant and (grant.product, grant.tenant, grant.subject) == (self.product, *key)
                assert grant.permissions == frozenset(permissions)
                status = client.get(self.root + "/session")
                assert status.status_code == 200
                state = status.json()
                assert (state["product"], state["tenant"], state["subject"]) == (self.product, *key)
                assert state["permissions"] == sorted(permissions)
                yield client
            finally:
                assert client.post(self.root + "/auth/logout").status_code == 200
                assert self.login.resolve(token) is None
                assert client.get(self.root + "/session").status_code == 401
