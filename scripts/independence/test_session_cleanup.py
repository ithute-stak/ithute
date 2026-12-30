"""Exercise session expiry under row contention in disposable PostgreSQL only."""

from pathlib import Path
from secrets import token_urlsafe
from time import perf_counter
import tomllib


def exercise(engine, product, secured, password):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import func, select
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
        for item in (later, token, other):
            login.logout(item)
            assert login.resolve(item) is None
        return duration


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from sqlalchemy import create_engine
    from ithute_shared.login import ProductLogin, initialize
    from ithute_shared.security import initialize as enable_security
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
                enable_security(engine, product)
                secured = exercise(engine, product, True, password)
                print(product, "locked-row login ms", basic, secured, flush=True)
            finally:
                engine.dispose()
                source.dispose()
    print(
        "14 products passed bounded cleanup and tenant isolation with security off and on"
    )


if __name__ == "__main__":
    run()
