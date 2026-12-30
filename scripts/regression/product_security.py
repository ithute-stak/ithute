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
from ithute_shared.security import ProductSecurity, initialize as setup, record
from ithute_shared.security.storage import events, requests
from ithute_shared.licensing import ProductLicenses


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
    # A verified requester can preview a change without gaining review rights.
    proposals = path + "/role-proposals"

    def preview(name="member", auth=maker):
        return client.post(proposals, json={"subject": name}, headers=auth)

    assert preview(auth=member).status_code == 401
    assert preview(auth=other).status_code == 403
    assert preview("maker").status_code == 403
    assert preview("absent").status_code == 404
    result = preview()
    assert result.status_code == 200, result.text
    assert "no-store" in result.headers["cache-control"]
    view = result.json()
    assert view.pop("catalog") == {"operator": ["hardware.collect"]}
    assert view["subject"] == "member" and view["current"] == ""
    assert view["version"] == 2 and view["history"] == 3
    assert client.get(queue, headers=checker).json() == []
    change = dict(view, role="operator", permissions=["hardware.collect"])
    for wrong, code_expected in (
        (dict(version=True), 422),
        (dict(version=0), 409),
        (dict(permissions=["hardware.read"]), 409),
        (dict(tenant="b"), 409),
        (dict(requester="checker"), 409),
        (dict(approve=True), 422),
        (dict(role="unknown"), 409),
        (dict(role="", permissions=[]), 409),
    ):
        assert (
            client.post(proposals, json={**change, **wrong}, headers=maker).status_code
            == code_expected
        )

    def submit(_):
        with TestClient(app) as c:
            return c.post(proposals, json=change, headers=maker)

    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(submit, range(2)))
    assert sorted(r.status_code for r in responses) == [200, 409]
    saved = next(r.json() for r in responses if r.status_code == 200)
    (pending,) = client.get(queue, headers=checker).json()
    assert saved == dict(change, id=pending["id"], status="pending")
    review = queue + "/" + saved["id"] + "/decision"
    assert (
        client.post(review, json=dict(approve=True), headers=maker).status_code == 403
    )
    assert (
        client.post(review, json=dict(approve=False), headers=checker).status_code
        == 200
    )
    assert submit(None).status_code == 409
    assert client.get(queue, headers=checker).json() == []
    print(
        "Scoped role preview, concurrent submission, rejection and stale replay passed"
    )
    # This operator can submit but cannot read the review queue or audit.
    operator = "proposer"
    seeds[operator] = pyotp.random_base32()
    login.provision("a", operator, operator, ["guard.request"], password=password)
    unverified = headers(authorize(operator))
    assert preview(auth=unverified).status_code == 403
    policy.enroll("a", operator, operator)
    moment = int(time())
    with patch("ithute_shared.security.time", return_value=moment):
        writer = headers(
            authorize(operator, otp=pyotp.TOTP(seeds[operator]).at(moment))
        )
    assert client.get(queue, headers=writer).status_code == 403
    assert client.get(path + "/audit", headers=writer).status_code == 403
    details = preview(auth=writer).json()
    rights = details.pop("catalog")["operator"]
    chosen = dict(details, role="operator", permissions=rights)

    def lookup(body=chosen, auth=writer, app_client=client):
        return app_client.post(proposals, json={"check_pending": body}, headers=auth)

    def counts():
        with engine.connect() as db:
            return tuple(
                len(db.execute(select(table)).all()) for table in (requests, events)
            )

    baseline = counts()
    assert lookup().status_code == 409
    assert lookup({"subject": "member"}).status_code == 422
    assert lookup(dict(chosen, history=True)).status_code == 422
    assert (
        client.post(
            proposals, json=dict(chosen, check_pending=chosen), headers=writer
        ).status_code
        == 422
    )
    assert counts() == baseline
    original_reply = client.post(proposals, json=chosen, headers=writer)
    assert original_reply.status_code == 200
    pending_receipt = original_reply.json()
    after = counts()
    assert after == (baseline[0] + 1, baseline[1] + 1)
    assert lookup(auth=other).status_code == 403
    assert lookup(auth=unverified).status_code == 401
    for invalid in (
        dict(tenant="b"),
        dict(product="security"),
        dict(history=chosen["history"] + 1),
        dict(version=chosen["version"] + 1),
        dict(permissions=[]),
        dict(role=""),
    ):
        assert lookup({**chosen, **invalid}).status_code == 409
    peer = lookup(dict(chosen, requester="maker"), maker)
    assert peer.status_code == 409 and pending_receipt["id"] not in peer.text
    original_rights = policy.roles["operator"]
    policy.roles["operator"] = ["hardware.view"]
    assert lookup().status_code == 409
    policy.roles["operator"] = original_rights
    with patch("ithute_shared.security.routes.time", return_value=int(time()) + 901):
        assert lookup().status_code == 409
    denied = create_app(verify=login)
    ProductLicenses("hardware", {}, [], required={"guard.request": "requests"}).install(
        denied
    )
    with TestClient(denied) as blocked:
        assert lookup(app_client=blocked).status_code == 403

    def verify_pending(_):
        with TestClient(app) as c:
            result = lookup(app_client=c)
            assert (
                result.status_code == 200
                and "no-store" in result.headers["cache-control"]
            )
            assert result.json() == pending_receipt

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(verify_pending, range(8)))
    assert counts() == after
    route = queue + "/" + pending_receipt["id"] + "/decision"
    assert client.post(route, json={"approve": True}, headers=writer).status_code == 403
    assert (
        client.post(route, json={"approve": False}, headers=checker).status_code == 200
    )
    assert lookup().status_code == 409
    assert client.post(proposals, json=chosen, headers=writer).status_code == 409
    assert counts() == (after[0], after[1] + 1)
    assert client.post(base + "/auth/logout", headers=writer).status_code == 200
    assert lookup().status_code == 401
    print(
        "Requester-only pending check passed concurrent reads, scope, expiry, revocation and no replay"
    )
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
    # A lost withdrawal reply can be verified without removing the grant. An
    # ambiguous audit stream must never be treated as a receipt.
    grant_id = request("operator").json()["id"]
    assert (
        client.post(
            queue + "/" + grant_id + "/decision",
            json={"approve": True},
            headers=checker,
        ).status_code
        == 200
    )
    withdrawal = preview().json()
    assert withdrawal.pop("catalog") == {"operator": ["hardware.collect"]}
    assert withdrawal["current"] == "operator"
    withdrawal.update(role="", permissions=[])
    removal = client.post(proposals, json=withdrawal, headers=maker).json()
    assert removal["status"] == "pending"
    assert lookup(withdrawal, maker).json() == removal
    assert (
        client.get(path + "/roles", headers=maker).json()["assignments"][0]["role"]
        == "operator"
    )
    with engine.begin() as db:
        record(db, "a", "role.requested", "maker", "member", removal["id"])
    assert lookup(withdrawal, maker).status_code == 409
    assert request("").status_code == 201
    # Even when the supplied history count is current, two live proposals conflict.
    assert (
        lookup(dict(withdrawal, history=withdrawal["history"] + 1), maker).status_code
        == 409
    )
    print(
        "Pending withdrawal left the grant intact and refused ambiguous audit and queue states"
    )
    client.close()
    engine.dispose()
    print(
        "Security retention, role approval race, MFA, session controls, audit and oversight passed"
    )


if __name__ == "__main__":
    run()
