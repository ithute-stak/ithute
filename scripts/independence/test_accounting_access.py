"""Standalone Accounting directory sign-in against synthetic, temporary login stores."""

import re
from secrets import token_urlsafe
from time import time
from uuid import uuid4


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


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    for mode in (False, True):
        run(mode)
