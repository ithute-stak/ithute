"""Authenticate synthetic workload actors with or without enrolled factors.

Only an in-memory secret provider is used. The caller owns the disposable
authentication database and logs each issued session out on cleanup.
"""
from secrets import token_urlsafe
from time import monotonic, sleep, time


class FixtureLogin:
    def __init__(self, product, engine, *, secured):
        from ithute_shared.login import ProductLogin, initialize
        from ithute_shared.security import ProductSecurity, initialize as controls

        initialize(engine, product)
        self.product = product
        self.factors = {}
        self.security = None
        if secured:
            controls(engine, product)
            self.security = ProductSecurity(
                product, engine, secret=lambda tenant, subject, reference:
                self.factors.get((tenant, subject, reference)))
        self.login = ProductLogin(product, engine, security=self.security)

    def provision_and_sign_in(self, tenant, subject, username, permissions):
        tenant, subject = str(tenant), str(subject)
        password = token_urlsafe(24)
        self.login.provision(tenant, subject, username, permissions, password=password)
        code = None
        if self.security:
            import pyotp

            ref = "disposable-workload-factor"
            seed = pyotp.random_base32()
            self.factors[(tenant, subject, ref)] = seed
            self.security.enroll(tenant, subject, ref)
            assert self.security.enrolled(tenant, subject)
            assert self.login.local(tenant, username, password) is None
            # Avoid a TOTP boundary while the actual password hash is checked.
            deadline = monotonic() + 10
            while 30 - time() % 30 < 3:
                if monotonic() >= deadline:
                    raise AssertionError("Synthetic factor window unavailable")
                sleep(.1)
            code = pyotp.TOTP(seed).now()
        issued = self.login.local(tenant, username, password, code=code)
        assert issued is not None
        token = issued["token"]
        session = self.login.resolve(token)
        assert session and session.product == self.product
        assert session.tenant == tenant and session.subject == subject
        assert session.permissions == frozenset(permissions)
        if self.security:
            # A consumed factor cannot issue another session.
            assert self.login.local(tenant, username, password, code=code) is None
            assert self.login.resolve(token) == session
        return token
