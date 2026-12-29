"""Disposable PostgreSQL only. No host accounts or remote providers."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import sys
from time import time
from unittest.mock import patch
import pyotp
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import DBAPIError

sys.path.insert(
    0, str(Path(__file__).resolve().parents[2] / "products/security/backend/src")
)
sys.path.insert(
    0, str(Path(__file__).resolve().parents[2] / "products/hardware/backend/src")
)
from ithute_hardware import create_app
from ithute_security import create_app as central
from ithute_shared import ProductSession
from ithute_shared.login import ProductLogin, initialize
from ithute_shared.security import ProductSecurity, initialize as setup
from ithute_shared.security.storage import events


def run():
    port = int(os.environ["PGPORT"])
    engine = create_engine(
        f"postgresql+psycopg://postgres@127.0.0.1:{port}/security_tmp",
        hide_parameters=True,
    )
    initialize(engine, "hardware")
    old = ProductLogin("hardware", engine)
    password = "synthetic passphrase"
    old.provision("a", "member", "member", ["hardware.read"], password=password)
    original = old.local("a", "member", password)["token"]
    setup(engine, "hardware")
    try:
        ProductLogin("hardware", engine)
    except ValueError:
        pass
    else:
        raise AssertionError("Controls omitted")
    seeds = {name: pyotp.random_base32() for name in ["maker", "checker", "member"]}
    policy = ProductSecurity(
        "hardware",
        engine,
        roles={"operator": ["hardware.collect"]},
        secret=lambda t, s, ref: seeds[s],
        oversight_tenants=["a"],
    )
    login = ProductLogin("hardware", engine, security=policy)
    assert login.resolve(original).permissions == {"hardware.read"}
    for name in ("maker", "checker"):
        login.provision(
            "a",
            name,
            name,
            ["guard.audit", "guard.request", "guard.review"],
            password=password,
        )
        policy.enroll("a", name, name)
    login.provision("b", "member", "member", ["hardware.read"], password=password)
    base = "/api/v1/hardware"
    path = base + "/tenants/a/security"
    app = create_app(verify=login)
    client = TestClient(app)

    def authorize(name, tenant="a", otp=None):
        data = dict(username=name, password=password, tenant=tenant)
        if otp:
            data["code"] = otp
        return client.post(base + "/auth/login", json=data)

    def headers(response):
        assert response.status_code == 200, response.text
        return {"Authorization": "Bearer " + response.json()["token"]}

    assert authorize("maker").status_code == 401
    now = int(time())
    with patch("ithute_shared.security.time", return_value=now):
        code = pyotp.TOTP(seeds["maker"]).at(now)
        maker = headers(authorize("maker", otp=code))
        assert authorize("maker", otp=code).status_code == 401
        checker = headers(
            authorize("checker", otp=pyotp.TOTP(seeds["checker"]).at(now))
        )
    other = headers(authorize("member", "b"))
    member = {"Authorization": "Bearer " + original}
    assert client.get(path + "/sessions", headers=other).status_code == 403
    assert client.get(path + "/audit", headers=member).status_code == 403
    assert client.get(path + "/roles", headers=maker).json()["catalog"] == policy.roles

    def request(role):
        return client.post(
            path + "/requests", json=dict(subject="member", role=role), headers=maker
        )

    assert request("platform.owner").status_code == 422
    key = request("operator").json()["id"]
    queue = path + "/requests"
    assert client.get(queue, headers=member).status_code == 403
    assert client.get(queue, headers=other).status_code == 403
    listing = client.get(queue, headers=checker)
    assert listing.status_code == 200 and "no-store" in listing.headers["cache-control"]
    (pending,) = listing.json()
    assert pending["id"] == key and len(key) == 32
    assert pending["tenant"] == "a" and pending["status"] == "pending"
    assert pending["target"] == "member" and pending["requester"] == "maker"
    assert pending["role"] == "operator" and pending["permissions"] == [
        "hardware.collect"
    ]
    assert pending["expires"] > int(time())
    decision = path + "/requests/" + key + "/decision"
    assert (
        client.post(decision, json={"approve": True}, headers=member).status_code == 403
    )
    assert (
        client.post(decision, json={"approve": "true"}, headers=checker).status_code
        == 422
    )
    assert (
        client.post(decision, json={"approve": True}, headers=maker).status_code == 403
    )

    def approve(_):
        with TestClient(app) as c:
            return c.post(decision, json={"approve": True}, headers=checker).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(approve, range(2))) == [200, 409]
    assert client.get(queue, headers=checker).json() == []
    assert client.get(base + "/session", headers=member).status_code == 401
    member = headers(authorize("member"))
    assert set(client.get(base + "/session", headers=member).json()["permissions"]) == {
        "hardware.collect",
        "hardware.read",
    }
    (item,) = client.get(path + "/sessions", headers=member).json()
    assert item["current"] and "fingerprint" not in item
    url = path + "/sessions/" + item["id"]
    assert client.delete(url, headers=checker).status_code == 404
    assert client.delete(url, headers=member).status_code == 200
    assert client.get(base + "/session", headers=member).status_code == 401
    rejected = request("").json()["id"]
    (removal,) = client.get(queue, headers=checker).json()
    assert (
        removal["id"] == rejected
        and removal["role"] == ""
        and removal["permissions"] == []
    )
    assert (
        client.post(
            path + "/requests/" + rejected + "/decision",
            json=dict(approve=False),
            headers=checker,
        ).json()["status"]
        == "rejected"
    )
    assert client.get(queue, headers=checker).json() == []
    revoke = request("").json()["id"]
    assert (
        client.post(
            path + "/requests/" + revoke + "/decision",
            json=dict(approve=True),
            headers=checker,
        ).status_code
        == 200
    )
    assert client.get(queue, headers=checker).json() == []
    assert login.resolve(authorize("member").json()["token"]).permissions == {
        "hardware.read"
    }
    assert client.get(base + "/session", headers=other).status_code == 200
    for _ in range(5):
        assert (
            client.post(
                base + "/auth/login",
                json=dict(username="member", tenant="a", password="wrong"),
            ).status_code
            == 401
        )
    history = client.get(path + "/audit", headers=checker)
    assert history.status_code == 200 and all(
        e["tenant"] == "a" for e in history.json()
    )
    assert "login.blocked" in history.text and "role.approved" in history.text
    for value in [password, code, original, *seeds.values()]:
        assert value not in history.text
    for stmt in (events.delete(), events.update().values(actor="changed")):
        try:
            with engine.begin() as db:
                db.execute(stmt)
        except DBAPIError:
            pass
        else:
            raise AssertionError("Audit mutation")
    try:
        setup(engine, "hardware")
    except DBAPIError:
        pass
    else:
        raise AssertionError("Repeated setup")
    with engine.connect() as db:
        assert len(db.execute(select(events)).all()) >= len(history.json())

    async def verify(token):
        return ProductSession(
            "security",
            "observer",
            "a",
            frozenset({"security.oversight"} if token == "yes" else set()),
            int(time()) + 120,
        )

    def summary(source, token="yes"):
        with TestClient(
            central(verify=verify, oversight={("a", "hardware"): source})
        ) as c:
            return c.get(
                "/api/v1/security/tenants/a/oversight/hardware",
                headers={"Authorization": "Bearer " + token},
            )

    report = summary(policy.summary)
    assert (
        report.status_code == 200
        and report.json()["blocked"] == 1
        and "member" not in report.text
    )
    assert summary(policy.summary, "no").status_code == 403
    for edit in [
        dict(tenant="b"),
        dict(product="domains"),
        dict(at=1),
        dict(secret="bad"),
    ]:
        assert summary(lambda t: {**report.json(), **edit}).status_code == 503
    try:
        policy.summary("b")
    except PermissionError:
        pass
    else:
        raise AssertionError("Unapproved tenant")
    client.close()
    engine.dispose()
    print(
        "Security retention, role approval race, MFA, session controls, audit and oversight passed"
    )


if __name__ == "__main__":
    run()
