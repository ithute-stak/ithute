"""Standalone Accounting directory sign-in against synthetic, temporary login stores."""

import re
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from secrets import token_urlsafe
from time import time
from uuid import UUID, uuid4


def run(secured):
    import pyotp
    from fastapi.testclient import TestClient
    from ithute_shared.login import ProductLogin, initialize
    from ithute_shared.security import ProductSecurity, initialize as controls

    from .fixture_login import fixture_login
    from .measure_workflows import accounting_fixture
    from .rehearse import disposable

    with disposable() as (fresh, _):
        engine = fresh("accounting_access")
        try:
            initialize(engine, "accounting")
            factor = pyotp.random_base32() if secured else None
            security = None
            if secured:
                controls(engine, "accounting")
                security = ProductSecurity(
                    "accounting", engine, secret=lambda *_: factor
                )
            login = ProductLogin("accounting", engine, security=security)
            left, right, subject = uuid4(), uuid4(), str(uuid4())
            app = accounting_fixture(login, left, right, subject)
            auth = "/api/v1/accounting/auth"
            companies = "/api/v1/accounting/companies"
            with TestClient(app, follow_redirects=False) as client:
                methods = client.get(auth + "/methods")
                assert methods.status_code == 200 and methods.json()["local"] is True
                assert methods.json()["security"] is secured
                for company, other in ((left, right), (right, left)):
                    tenant = str(company)
                    fields = dict(
                        tenant=tenant, username="viewer", password=token_urlsafe(26)
                    )
                    login.provision(
                        tenant,
                        subject,
                        "viewer",
                        ["accounting.read"],
                        password=fields["password"],
                    )
                    if secured:
                        security.enroll(tenant, subject, "fixture")
                    issued = fixture_login(client, auth + "/login", fields, seed=factor)
                    assert "no-store" in issued.headers["cache-control"]
                    body = issued.json()
                    assert re.fullmatch(
                        r"local\.accounting\.[a-zA-Z0-9_-]{43}", body["token"]
                    )
                    assert (
                        type(body["expires_at"]) is int and body["expires_at"] > time()
                    )
                    headers = {"Authorization": "Bearer " + body["token"]}
                    result = client.get(companies, headers=headers)
                    assert (
                        result.status_code == 200
                        and "no-store" in result.headers["cache-control"]
                    )
                    assert [row["id"] for row in result.json()] == [tenant]
                    assert (
                        client.get(companies + "/" + tenant, headers=headers).json()
                        == result.json()[0]
                    )
                    assert (
                        client.get(
                            companies + "/" + str(other), headers=headers
                        ).status_code
                        == 404
                    )
                    assert (
                        client.get(
                            companies + "/" + str(other) + "/accounts", headers=headers
                        ).status_code
                        == 404
                    )
                    reply = client.post(auth + "/logout", headers=headers)
                    assert reply.status_code == 200 and reply.json() == {
                        "revoked": True
                    }
                    assert client.get(companies, headers=headers).status_code == 401
                denied = dict(
                    tenant=str(left), username="restricted", password=token_urlsafe(26)
                )
                login.provision(
                    str(left),
                    subject + "x",
                    "restricted",
                    [],
                    password=denied["password"],
                )
                if secured:
                    security.enroll(str(left), subject + "x", "fixture")
                limited = fixture_login(client, auth + "/login", denied, seed=factor)
                headers = {"Authorization": "Bearer " + limited.json()["token"]}
                assert client.get(companies, headers=headers).status_code == 403
                assert client.post(auth + "/logout", headers=headers).status_code == 200
        finally:
            engine.dispose()
    print(
        f"Accounting company sign-in, scoped selection and logout passed (MFA={secured})"
    )


def claim(client, tenant, other, purpose, ticket):
    path = "/api/v1/accounting/auth/account/redeem"
    body = dict(
        tenant=tenant, purpose=purpose, token=ticket, password=token_urlsafe(24)
    )
    for change in [
        dict(tenant=other),
        dict(purpose="recover" if purpose == "register" else "register"),
        dict(password="short"),
        dict(permissions=["accounting.read"]),
    ]:
        assert client.post(path, json=body | change).status_code == 400

    ready = Barrier(2, timeout=20)

    def attempt(_):
        ready.wait()
        result = client.post(path, json=body)
        assert "no-store" in result.headers["cache-control"]
        if result.status_code == 204:
            assert not result.content
        return result.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, range(2))) == [204, 400]
    assert client.post(path, json=body).status_code == 400
    return body["password"]


def lifecycle_check(secured):
    import pyotp
    from fastapi.testclient import TestClient
    from ithute_shared.login import ProductLogin, initialize
    from ithute_shared.login.lifecycle import Lifecycle, initialize as enable
    from ithute_shared.security import ProductSecurity, initialize as controls

    from .measure_workflows import accounting_fixture
    from .rehearse import disposable

    with disposable() as (fresh, _):
        engine = fresh("accounting_codes")
        try:
            initialize(engine, "accounting")
            factor = pyotp.random_base32()
            security = None
            if secured:
                controls(engine, "accounting")
                security = ProductSecurity(
                    "accounting", engine, secret=lambda *_: factor
                )
            login = ProductLogin("accounting", engine, security=security)
            left, right, subject = uuid4(), uuid4(), str(uuid4())
            tenant, other = str(left), str(right)
            app = accounting_fixture(login, left, right, subject)
            auth = "/api/v1/accounting/auth"
            companies = "/api/v1/accounting/companies"
            with TestClient(app, follow_redirects=False) as client:
                assert not client.get(auth + "/methods").json().get("lifecycle")
                assert client.post(auth + "/account/redeem", json={}).status_code == 404

            enable(engine, "accounting")
            lifecycle = Lifecycle(login)
            lifecycle.install(app)
            with TestClient(app, follow_redirects=False) as client:
                methods = client.get(auth + "/methods").json()
                assert methods["local"] is True and methods["lifecycle"] is True

                def session(fields):
                    result = client.post(auth + "/login", json=fields)
                    assert result.status_code == 200
                    return {"Authorization": "Bearer " + result.json()["token"]}

                def visible(headers, expected):
                    result = client.get(companies, headers=headers)
                    assert result.status_code == 200
                    assert [row["id"] for row in result.json()] == [expected]

                invited = claim(
                    client,
                    tenant,
                    other,
                    "register",
                    lifecycle.invite(tenant, "newcomer"),
                )
                newcomer = session(
                    dict(tenant=tenant, username="newcomer", password=invited)
                )
                assert client.get(companies, headers=newcomer).status_code == 403

                # The same subject has two memberships. Only one password is reset.
                for company in (tenant, other):
                    secret = token_urlsafe(24)
                    login.provision(
                        company,
                        subject,
                        "viewer",
                        ["accounting.read"],
                        password=secret,
                    )
                    if company == other:
                        unaffected = session(
                            dict(tenant=other, username="viewer", password=secret)
                        )
                    else:
                        fields = dict(tenant=tenant, username="viewer", password=secret)
                if secured:
                    security.enroll(tenant, subject, "fixture")
                boundary = int(time()) // 30 * 30

                def start(at):
                    if not secured:
                        return session(fields)
                    with patch("ithute_shared.security.time", return_value=at):
                        assert (
                            client.post(auth + "/login", json=fields).status_code == 401
                        )
                        return session(fields | dict(code=pyotp.TOTP(factor).at(at)))

                old = start(boundary)
                visible(old, tenant)
                with patch(
                    "ithute_shared.login.lifecycle.time",
                    return_value=int(time()) - 3601,
                ):
                    expired = lifecycle.recover(tenant, subject)
                rejected = dict(
                    tenant=tenant,
                    purpose="recover",
                    token=expired,
                    password=token_urlsafe(24),
                )
                assert (
                    client.post(auth + "/account/redeem", json=rejected).status_code
                    == 400
                )
                superseded = lifecycle.recover(tenant, subject)
                current = lifecycle.recover(tenant, subject)
                rejected["token"] = superseded
                assert (
                    client.post(auth + "/account/redeem", json=rejected).status_code
                    == 400
                )
                visible(old, tenant)
                replacement = claim(client, tenant, other, "recover", current)
                assert client.get(companies, headers=old).status_code == 401
                visible(unaffected, other)
                if secured:
                    assert security.enrolled(tenant, subject)
                assert client.post(auth + "/login", json=fields).status_code == 401
                fields["password"] = replacement
                updated = start(boundary + 30)
                visible(updated, tenant)
                assert (
                    client.get(companies + "/" + other, headers=updated).status_code
                    == 404
                )
        finally:
            engine.dispose()
    print(
        f"Accounting invitation, recovery race and tenant isolation passed (MFA={secured})"
    )


def identity_check(secured):
    """Exercise Accounting grants after the shared simulated OIDC redirect."""
    import pyotp
    from fastapi.testclient import TestClient
    from ithute_shared.login import ProductLogin, initialize
    from ithute_shared.login.oidc import Identity
    from ithute_shared.security import ProductSecurity, initialize as controls

    from scripts.regression import product_login as provider
    from .measure_workflows import accounting_fixture
    from .rehearse import disposable

    with disposable() as (fresh, _):
        engine = fresh("accounting_identity")
        try:
            initialize(engine, "accounting")
            factor = pyotp.random_base32() if secured else None
            security = None
            if secured:
                controls(engine, "accounting")
                security = ProductSecurity(
                    "accounting", engine, secret=lambda *_: factor
                )
            login = ProductLogin(
                "accounting",
                engine,
                identity=Identity(
                    provider.issuer, "accounting", provider.public, provider.origin
                ),
                security=security,
            )
            subject, other = str(uuid4()), uuid4()
            app = accounting_fixture(login, UUID(provider.tenant), other, subject)
            login.provision(
                provider.tenant,
                subject,
                "viewer",
                ["accounting.read"],
                password=token_urlsafe(24),
                external_id=provider.user,
            )
            if secured:
                security.enroll(provider.tenant, subject, "fixture")
            with TestClient(
                app, base_url=provider.origin, follow_redirects=False
            ) as client:
                auth = "/api/v1/accounting/auth"
                companies = "/api/v1/accounting/companies"
                assert client.get(auth + "/methods").json()["sso"] is True
                returns = []

                def inspect_callback(response):
                    if (
                        response.url.path == auth + "/sso/callback"
                        and response.status_code == 303
                    ):
                        assert "no-store" in response.headers["cache-control"]
                        returns.append(response.headers["location"])

                client.event_hooks["response"].append(inspect_callback)
                provider.authenticate(client, "accounting", offline=True)
                provider.authenticate(client, "accounting", aud="office")
                provider.authenticate(client, "accounting", sub=str(uuid4()))
                assert not returns
                token = provider.authenticate(client, "accounting", factor=factor)
                assert returns == [provider.origin + "/?ithute_login=accounting"]
                headers = {"Authorization": "Bearer " + token}
                visible = client.get(companies, headers=headers)
                assert visible.status_code == 200
                assert [row["id"] for row in visible.json()] == [provider.tenant]
                assert (
                    client.get(
                        companies + "/" + str(other), headers=headers
                    ).status_code
                    == 404
                )
                assert client.post(auth + "/logout", headers=headers).json() == {
                    "revoked": True
                }
                assert client.get(companies, headers=headers).status_code == 401
        finally:
            engine.dispose()
    print(
        f"Accounting simulated Identity callback, grants and revocation passed (MFA={secured})"
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    for mode in (False, True):
        run(mode)
        lifecycle_check(mode)
        identity_check(mode)
