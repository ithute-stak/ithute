"""Restore a synthetic Identity store captured before an issuer logout."""

from dataclasses import replace
from json import dumps
from secrets import token_urlsafe
from time import time


def exercise_receipts(source, copy, history):
    import jwt
    from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    from ithute_shared.login import ProductLogin, fingerprint
    from ithute_shared.login.logout_events import consume
    from ithute_shared.login.oidc import Identity, install
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from ithute_shared.login.upgrades import apply
    from ithute_shared.security import ProductSecurity
    from sqlalchemy import event, select, text
    from sqlalchemy.exc import OperationalError
    from ithute_shared.login.logout_events import receipts
    from ithute_shared.login.storage import sessions
    from .identity_recovery import reconcile, stage_receipts
    from .logout_recovery import LogoutReceiptsV1
    from .test_customer_profile_seed import reject

    product = history.product
    key = generate_private_key(public_exponent=65537, key_size=2048)
    pem = (
        key.public_key()
        .public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    provider = Identity(history.issuer, "fixture", pem, "https://app.example.invalid")
    now = int(time())
    history = replace(history, cutoff=now)

    def linked(engine):
        return ProductLogin(
            product,
            engine,
            security=ProductSecurity(product, engine),
            identity=provider,
        )

    def logout():
        claims = dict(
            iss=provider.issuer,
            aud=provider.client_id,
            sub="external",
            tenant="b",
            product=product,
            jti=token_urlsafe(24),
            iat=now,
            exp=now + 240,
            events={"http://schemas.openid.net/event/backchannel-logout": {}},
        )
        token = jwt.encode(
            claims, key, algorithm="RS256", headers={"typ": "logout+jwt"}
        )
        # Independent expectation from the simulated issuer, never from a database.
        row = (
            fingerprint(history.issuer + "\n" + claims["jti"]),
            fingerprint(dumps(claims, sort_keys=True, separators=(",", ":"))),
            now + 300,
        )
        return token, row

    with source.begin() as db:
        assert apply(db, product, ("logout_receipts",)) == ("logout_receipts",)
    origin = linked(source)
    first, retained = logout()
    assert consume(origin, "b", first)
    stale = copy("receipts")
    second, missing = logout()
    assert consume(origin, "b", second)
    review = LogoutReceiptsV1(product, history.issuer, now, (retained, missing))
    reject(lambda: reconcile(source, stale, history))
    reject(lambda: reconcile(source, stale, history, logout=review))

    def inventory():
        with stale.connect() as db:
            return {tuple(row) for row in db.execute(select(receipts))}

    def stage(candidate=review, *, write=True):
        with stale.begin() as db:
            return stage_receipts(db, source, history, candidate, apply=write)

    preview = dict(retained=2, missing=1, inserted=0)
    assert stage(write=False) == preview
    assert inventory() == {retained}
    for change in (
        dict(product="foreign"),
        dict(issuer="https://other.example.invalid"),
        dict(cutoff=now - 1),
        dict(rows=(retained, retained)),
        dict(rows=(retained,)),
        dict(rows=(missing,)),
        dict(rows=(retained, (missing[0], "wrong", now + 300))),
        dict(rows=(retained, (missing[0], "0" * 64, now + 300))),
        dict(rows=(retained, (missing[0], missing[1], now + 301))),
        dict(rows=(retained, (missing[0], missing[1], True))),
    ):
        reject(lambda: stage(replace(review, **change)))
    reject(lambda: stage(None))

    with stale.begin() as db:
        db.execute(
            text("ALTER TABLE product_login.logout_receipts ENABLE ROW LEVEL SECURITY")
        )
    reject(stage)
    with stale.begin() as db:
        db.execute(
            text("ALTER TABLE product_login.logout_receipts DISABLE ROW LEVEL SECURITY")
        )
        db.execute(receipts.update().values(content="0" * 64))
    reject(stage)
    assert inventory() == {(retained[0], "0" * 64, retained[2])}
    with stale.begin() as db:
        db.execute(receipts.update().values(content=retained[1]))
    with source.begin() as db:
        reject(lambda: stage_receipts(db, source, history, review, apply=True))

    # A failure after the first insert must undo only the recovery savepoint.
    def drift(conn, cursor, stmt, params, context, many):
        if stmt.startswith("INSERT INTO product_login.logout_receipts"):
            with source.begin() as writer:
                writer.execute(
                    receipts.update()
                    .where(receipts.c.digest == missing[0])
                    .values(expires=now + 299)
                )

    with stale.begin() as db:
        db.execute(text("CREATE TEMP TABLE marker AS SELECT 1 AS value"))
        event.listen(db, "after_cursor_execute", drift)
        try:
            reject(lambda: stage_receipts(db, source, history, review, apply=True))
        finally:
            event.remove(db, "after_cursor_execute", drift)
        assert db.scalar(text("SELECT value FROM marker")) == 1
    assert inventory() == {retained}
    with source.begin() as db:
        db.execute(
            receipts.update()
            .where(receipts.c.digest == missing[0])
            .values(expires=missing[2])
        )

    with stale.begin() as db:
        previous = db.scalar(text("SHOW search_path"))
        assert stage_receipts(db, source, history, review, apply=True) == dict(
            preview, inserted=1
        )
        assert db.scalar(text("SHOW search_path")) == previous
        # A concurrent recovery attempt cannot race the caller's commit decision.
        try:
            stage()
        except OperationalError as exc:
            assert exc.orig.sqlstate == "55P03"
        else:
            raise AssertionError("Competing receipt writer accepted")
        db.rollback()
    assert inventory() == {retained}
    assert stage() == dict(preview, inserted=1)
    assert stage() == dict(retained=2, missing=0, inserted=0)
    assert inventory() == {retained, missing}
    assert reconcile(source, stale, history, logout=review)["receipts"] == 2

    recovered = linked(stale)
    session = recovered.federated("b", history.issuer, "external", now + 240)
    assert session
    reject(stage)
    assert not consume(recovered, "b", second)
    with stale.connect() as db:
        assert db.scalar(select(sessions.c.fingerprint)) == fingerprint(
            session["token"]
        )
    app = FastAPI()
    install(app, recovered, "/sso")
    with TestClient(app, base_url=provider.origin) as client:
        client.cookies.set("__Host-" + product + "-login-ready", session["token"])
        response = client.post("/sso/finish", headers={"origin": provider.origin})
        assert response.status_code == 200
        active = response.json()["token"]
    assert recovered.resolve(active).tenant == "b"
    assert not consume(recovered, "b", second)
    assert recovered.resolve(active).tenant == "b"
    assert recovered.revoke_federated("b", history.issuer, "external")
    assert recovered.resolve(active) is None
    stale.dispose()
    print(
        product,
        "stale logout receipt recovery, rollback, conflict, race and replay passed",
        flush=True,
    )
