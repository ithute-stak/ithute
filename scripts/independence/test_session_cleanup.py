"""Exercise session expiry under row contention in disposable PostgreSQL only."""

from pathlib import Path
from secrets import token_urlsafe
from time import perf_counter
import tomllib


def exercise(engine, product, secured, password):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import func, select, text
    from ithute_shared.login import ProductLogin, fingerprint
    from ithute_shared.login.storage import accounts, sessions
    from ithute_shared.security import ProductSecurity
    from .rehearse import elapsed

    policy = ProductSecurity(product, engine) if secured else None
    login = ProductLogin(product, engine, security=policy)
    app = FastAPI()
    login.install(app, product)
    prefix = "/api/v1/" + product
    stale = login.local("first", "viewer", password)["token"]
    other = login.local("first", "viewer", password)["token"]
    locked = sessions.c.fingerprint == fingerprint(stale)
    remaining = (
        select(func.count()).select_from(sessions).where(sessions.c.expires <= 2)
    )
    with engine.begin() as db:
        owner = db.execute(select(accounts.c.id).filter_by(tenant="first")).scalar_one()
        assert (
            db.execute(sessions.update().where(locked).values(expires=1)).rowcount == 1
        )
        # One more unlocked row than the configured 128-row batch.
        db.execute(
            sessions.insert(),
            [
                dict(
                    account=owner, fingerprint=fingerprint(token_urlsafe(32)), expires=2
                )
                for _ in range(129)
            ],
        )
    assert login.resolve(stale) is None
    assert login.resolve(other).tenant == "first"

    def account_state():
        # A row lock changes xmax. Only a new row version should change xmin.
        with engine.connect() as db:
            return db.execute(text("""
                SELECT xmin::text, failures, retry FROM product_login.accounts
                WHERE tenant='second' AND subject='member'
            """)).one()

    before = account_state()
    assert before[1:] == (0, 0)
    with TestClient(app) as client:

        def issue():
            start = perf_counter()
            response = client.post(
                prefix + "/auth/login",
                json=dict(
                    tenant="second",
                    username="viewer",
                    password=password,
                ),
            )
            duration = elapsed(start)
            assert response.status_code == 200
            assert "no-store" in response.headers["cache-control"]
            token = response.json()["token"]
            identity = login.resolve(token)
            assert identity.tenant == "second" and identity.product == product
            assert identity.subject == "member"
            assert identity.permissions == {product + ".read"}
            return token, duration

        with engine.begin() as blocker:
            assert (
                blocker.scalar(
                    select(sessions.c.expires).where(locked).with_for_update()
                )
                == 1
            )
            token, duration = issue()
            assert blocker.scalar(remaining) == 2
            assert login.resolve(stale) is None
            assert login.resolve(other).tenant == "first"
            headers = {"Authorization": "Bearer " + token}
            for tenant, expected in (("second", 200), ("first", 403)):
                path = prefix + "/tenants/" + tenant + "/account"
                assert client.get(path, headers=headers).status_code == expected

        later, _ = issue()
        with engine.connect() as db:
            assert db.scalar(remaining) == 0
        assert login.resolve(stale) is None
        assert login.resolve(other).tenant == "first"
        assert login.resolve(token).tenant == "second"
        assert later != token
        assert account_state() == before, "Clean sign-in rewrote the account"

        # Still record an actual failure and clear both counters on recovery.
        assert login.local("second", "viewer", token_urlsafe(24)) is None
        failed = account_state()
        assert failed[0] != before[0] and failed[1:] == (1, 0)
        with engine.begin() as db:
            db.execute(
                accounts.update()
                .filter_by(tenant="second", subject="member")
                .values(failures=5, retry=1)
            )
        recovered, _ = issue()
        after = account_state()
        assert after[0] != failed[0] and after[1:] == (0, 0)
        assert login.resolve(token).tenant == "second"
        for item in (recovered, later, token, other):
            login.logout(item)
            assert login.resolve(item) is None
        return duration


def check_identity_cleanup(engine, product, secured):
    """An unrelated expired invitation and SSO flow cannot delay another tenant."""
    from time import time
    from types import SimpleNamespace
    from urllib.parse import parse_qs, urlsplit

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import func, select
    from ithute_shared.login import ProductLogin, fingerprint
    from ithute_shared.login.lifecycle import Lifecycle, tickets
    from ithute_shared.login.storage import flows
    from ithute_shared.security import ProductSecurity

    mode = "secure" if secured else "basic"
    exchanges = []

    def exchange(code, redirect, flow):
        assert code == "fixture" and flow.tenant == "second"
        exchanges.append(flow.state)
        return mode, int(time()) + 300

    provider = SimpleNamespace(
        origin="https://product.invalid",
        issuer="https://identity.invalid",
        client_id=product,
        exchange=exchange,
    )
    login = ProductLogin(
        product,
        engine,
        identity=provider,
        security=ProductSecurity(product, engine) if secured else None,
    )
    login.provision("second", mode, mode, [product + ".read"], external_id=mode)
    lifecycle = Lifecycle(login)
    app = FastAPI()
    login.install(app, product)
    root = "/api/v1/" + product + "/auth/sso"

    def browser():
        return TestClient(app, base_url=provider.origin, follow_redirects=False)

    def start(client, tenant):
        result = client.get(root + "/start", params={"tenant": tenant})
        assert (
            result.status_code == 303 and "no-store" in result.headers["Cache-Control"]
        )
        return parse_qs(urlsplit(result.headers["location"]).query)["state"][0]

    def callback(client, state):
        return client.get(
            root + "/callback", params={"state": state, "code": "fixture"}
        )

    def refuse(token, tenant, purpose):
        try:
            lifecycle.redeem(tenant, purpose, token, token_urlsafe(24))
        except ValueError:
            return
        raise AssertionError("Expired or superseded grant was accepted")

    with browser() as old, browser() as current:
        ticket = lifecycle.invite("first", "expired")
        state = start(old, "first")
        keys = (
            (tickets, tickets.c.digest, fingerprint(ticket)),
            (flows, flows.c.state, fingerprint(state)),
        )
        with engine.begin() as db:
            for table, key, value in keys:
                assert (
                    db.execute(
                        table.update().where(key == value).values(expires=1)
                    ).rowcount
                    == 1
                )
            db.execute(
                tickets.insert(),
                [
                    dict(
                        digest=fingerprint(token_urlsafe(32)),
                        tenant="first",
                        subject=mode,
                        name=f"prior-{i}",
                        purpose="register",
                        expires=2,
                    )
                    for i in range(129)
                ],
            )
            db.execute(
                flows.insert(),
                [
                    dict(
                        state=fingerprint(token_urlsafe(32)),
                        tenant="first",
                        binding="unused",
                        nonce="unused",
                        verifier="unused",
                        issuer=provider.issuer,
                        client=product,
                        expires=2,
                    )
                    for _ in range(129)
                ],
            )

        def remaining(db, table):
            return db.scalar(
                select(func.count()).select_from(table).where(table.c.expires <= 2)
            )

        with engine.begin() as blocker:
            for table, key, value in keys:
                assert (
                    blocker.scalar(
                        select(table.c.expires).where(key == value).with_for_update()
                    )
                    == 1
                )
            recovery = lifecycle.recover("second", "member")
            active = start(current, "second")
            for table, key, value in keys:
                assert remaining(blocker, table) == 2
                assert blocker.scalar(select(table.c.expires).where(key == value)) == 1
            refuse(ticket, "first", "register")
            assert callback(old, state).status_code == 401 and not exchanges

        # Sweep deferred rows. Do not consume a live item from a different tenant.
        lifecycle.invite("first", "later-" + mode)
        start(old, "first")
        with engine.connect() as db:
            for table, _, _ in keys:
                assert remaining(db, table) == 0
            assert (
                db.scalar(
                    select(tickets.c.tenant).where(
                        tickets.c.digest == fingerprint(recovery)
                    )
                )
                == "second"
            )
            assert (
                db.scalar(
                    select(flows.c.tenant).where(flows.c.state == fingerprint(active))
                )
                == "second"
            )
        lifecycle.recover("second", "member")
        refuse(recovery, "second", "recover")
        cookie = "__Host-" + product + "-login"
        binding = current.cookies[cookie]
        assert callback(current, active).status_code == 303
        assert cookie not in current.cookies
        result = current.post(root + "/finish", headers={"Origin": provider.origin})
        assert result.status_code == 200
        token = result.json()["token"]
        user = login.resolve(token)
        assert (
            user.tenant == "second" and user.subject == mode and user.product == product
        )
        assert user.permissions == {product + ".read"}
        login.logout(token)
        assert login.resolve(token) is None
        # Replay with the original browser binding as well as the consumed state.
        current.cookies.set(cookie, binding)
        assert callback(current, active).status_code == 401
        with engine.connect() as db:
            assert (
                db.scalar(
                    select(flows.c.state).where(flows.c.state == fingerprint(active))
                )
                is None
            )
        assert exchanges == [fingerprint(active)]


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from sqlalchemy import create_engine
    from ithute_shared.login import ProductLogin, initialize
    from ithute_shared.security import initialize as enable_security
    from ithute_shared.login.lifecycle import initialize as enable_tickets
    from .rehearse import disposable

    catalog = Path(__file__).resolve().parents[2] / "products/catalog.toml"
    products = tomllib.loads(catalog.read_text())["products"]
    assert len(products) == 14
    with disposable() as (fresh, _):
        for product in sorted(products):
            source = fresh("expiry_" + product)
            # Bound lock waits only. Password hashing uses its normal parameters.
            engine = create_engine(
                source.url,
                connect_args={"options": "-c lock_timeout=350ms"},
                hide_parameters=True,
            )
            try:
                initialize(engine, product)
                login = ProductLogin(product, engine)
                password = token_urlsafe(24)
                for tenant in ("first", "second"):
                    login.provision(
                        tenant,
                        "member",
                        "viewer",
                        [product + ".read"],
                        password=password,
                    )
                basic = exercise(engine, product, False, password)
                enable_tickets(engine, product)
                check_identity_cleanup(engine, product, False)
                enable_security(engine, product)
                secured = exercise(engine, product, True, password)
                check_identity_cleanup(engine, product, True)
                print(
                    product,
                    "locked invitation, reset and simulated SSO passed in both modes",
                )
                print(product, "locked-row login ms", basic, secured, flush=True)
            finally:
                engine.dispose()
                source.dispose()
    print(
        "14 products passed bounded cleanup and tenant isolation with security off and on"
    )


if __name__ == "__main__":
    run()
