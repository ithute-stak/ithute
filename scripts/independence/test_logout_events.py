"""Synthetic issuer and disposable product logins. No network provider or listener."""

from concurrent.futures import ThreadPoolExecutor
from secrets import token_urlsafe
from threading import Barrier
from time import time
from unittest.mock import patch


def exercise_events(products, fresh):
    from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    signing = generate_private_key(public_exponent=65537, key_size=2048)
    other = generate_private_key(public_exponent=65537, key_size=2048)
    pem = (
        signing.public_key()
        .public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    for product in products:
        engine = fresh("logout_" + product)
        try:
            exercise(product, engine, signing, other, pem)
        finally:
            engine.dispose()
    print(
        len(products),
        "signed logout checks passed with security disabled and enabled, race and replay",
        flush=True,
    )


def exercise(product, engine, signing, other, pem):
    import jwt
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import select, func
    from ithute_shared.login import ProductLogin, fingerprint, initialize
    from ithute_shared.login.logout_events import consume, receipts
    from ithute_shared.login.oidc import Identity, install
    from ithute_shared.login.upgrades import apply, plan
    from ithute_shared.security import ProductSecurity, initialize as secure
    from ithute_shared.security.storage import devices, events

    initialize(engine, product)
    extension = ("logout_receipts",)
    with engine.begin() as db:
        assert apply(db, product, extension) == extension
        db.rollback()
    with engine.begin() as db:
        assert plan(db, product, extension) == extension
        assert apply(db, product, extension) == extension
        assert apply(db, product, extension) == ()
    provider = Identity(
        "https://id.example.invalid", "fixture", pem, "https://app.example.invalid"
    )
    login = ProductLogin(product, engine, identity=provider)
    password = token_urlsafe(24)
    for tenant in ("a", "b"):
        login.provision(
            tenant,
            "member",
            "member",
            [product + ".read"],
            external_id="linked",
            password=password if tenant == "a" else None,
        )

    def pending(tenant="a"):
        return login.federated(tenant, provider.issuer, "linked", int(time()) + 600)[
            "token"
        ]

    def finish(token, status=200):
        app = FastAPI()
        install(app, login, "/sso")
        with TestClient(app, base_url=provider.origin) as client:
            client.cookies.set("__Host-" + product + "-login-ready", token)
            result = client.post("/sso/finish", headers={"origin": provider.origin})
            assert result.status_code == status, result.status_code
            if status == 200:
                return result.json()["token"]

    def signed(*, key=signing, typ="logout+jwt", **updates):
        now = int(time())
        data = dict(
            iss=provider.issuer,
            aud=provider.client_id,
            sub="linked",
            tenant="a",
            product=product,
            jti=token_urlsafe(24),
            iat=now,
            exp=now + 120,
            events={"http://schemas.openid.net/event/backchannel-logout": {}},
        )
        data.update(updates)
        return jwt.encode(data, key, algorithm="RS256", headers={"typ": typ})

    def reject(event, target=None):
        try:
            consume(target or login, "a", event)
        except ValueError:
            return
        raise AssertionError("Invalid event accepted")

    active = finish(pending())
    foreign = finish(pending("b"))
    for token in (
        "",
        "invalid",
        signed(key=other),
        signed(typ="JWT"),
        signed(iss="https://other.invalid"),
        signed(product=product + "_other"),
        signed(aud="other"),
        signed(aud=["fixture"]),
        signed(tenant="b"),
        signed(events={}),
        signed(events={"logout": {}}),
        signed(sid="session"),
        signed(nonce="id"),
        signed(sub=""),
        signed(jti=" "),
        signed(iat=int(time()) + 60),
        signed(exp=int(time()) - 60),
        signed(exp=int(time()) + 600),
        signed(iat=str(int(time()))),
        signed(exp=True),
    ):
        reject(token)
    reject(signed(), ProductLogin(product, engine))
    reject(
        signed(),
        ProductLogin(
            product,
            engine.execution_options(isolation_level="AUTOCOMMIT"),
            identity=provider,
        ),
    )
    with engine.connect() as db:
        assert db.scalar(select(func.count()).select_from(receipts)) == 0
    assert login.resolve(active) and login.resolve(foreign)
    assert consume(login, "a", signed(sub="unlinked"))
    assert login.resolve(active)
    prior_id = token_urlsafe(24)
    before = signed(jti=prior_id)
    assert consume(login, "a", before)
    assert login.resolve(active) is None and login.resolve(foreign)

    secure(engine, product)
    login = ProductLogin(
        product, engine, identity=provider, security=ProductSecurity(product, engine)
    )
    local = login.local("a", "member", password)["token"]
    grant = login.resolve(local)
    assert grant
    active = finish(pending())
    held = pending()
    assert not consume(login, "a", before)
    reject(signed(jti=prior_id, sub="changed"), login)
    try:
        consume(login, "b", signed(jti=prior_id, tenant="b"))
    except ValueError as exc:
        assert str(exc) == "Conflicting logout receipt"
    else:
        raise AssertionError("Cross-tenant event ID collision accepted")
    assert login.resolve(active)
    event = signed()
    # Fail after the receipt and session deletion. The same event must remain usable.
    with patch(
        "ithute_shared.security.record", side_effect=RuntimeError("audit unavailable")
    ):
        try:
            consume(login, "a", event)
        except RuntimeError as exc:
            assert str(exc) == "audit unavailable"
        else:
            raise AssertionError("Missing audit accepted")
    assert login.resolve(active)
    with patch(
        "ithute_shared.login.logout_events.time",
        side_effect=[time(), time(), time() + 600],
    ):
        reject(event, login)
    assert login.resolve(active)
    barrier = Barrier(2, timeout=15)

    def deliver(_):
        barrier.wait()
        return consume(login, "a", event)

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(deliver, range(2))) == [False, True]
    finish(held, 401)
    assert login.resolve(active) is None
    assert login.resolve(local) == grant
    assert login.resolve(foreign).tenant == "b"
    with engine.connect() as db:
        assert set(db.scalars(select(devices.c.fingerprint))) == {fingerprint(local)}
        assert db.execute(
            select(events.c.tenant, events.c.target).where(
                events.c.action == "identity.logout"
            )
        ).all() == [("a", "member")]
        assert db.scalar(select(func.count()).select_from(receipts)) == 3
    later = finish(pending())
    assert not consume(login, "a", event)
    assert login.resolve(later) and login.resolve(local) == grant


if __name__ == "__main__":
    from pathlib import Path
    import tomllib
    from .rehearse import disposable

    if not __debug__:
        raise RuntimeError("Assertions required")
    catalog = tomllib.loads(
        (Path(__file__).resolve().parents[2] / "products/catalog.toml").read_text()
    )["products"]
    assert len(catalog) == 14
    with disposable() as (fresh, pg):
        exercise_events(catalog, fresh)
