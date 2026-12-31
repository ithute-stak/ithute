"""A competing reviewer wins before the compiled operator submits an approval."""

from contextlib import contextmanager
from pathlib import Path
from secrets import token_urlsafe
from threading import Event
from time import time
from uuid import uuid4

from fastapi.staticfiles import StaticFiles
from httpx import Client
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from ithute_customer_operations import create_app, storage as m
from ithute_customer_operations.service import Customers, Plan
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize

from .browser_controls import reply, run_local, sign_in, sign_out
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot

PRODUCT = "customer_operations"
ROOT = "/api/v1/" + PRODUCT
BUILD = (
    Path(__file__).resolve().parents[2] / "products" / PRODUCT / "frontend/build/web"
)


@contextmanager
def fixture(engine, auth):
    tenant, applicant, operator, other = (uuid4() for _ in range(4))
    m.initialize(engine)
    initialize(auth, PRODUCT)
    login = ProductLogin(PRODUCT, auth)
    sessions = sessionmaker(engine)
    with sessions.begin() as db:
        db.add(m.Account(tenant_id=tenant))

    def provision(actor, name, permission):
        key = token_urlsafe(24)
        login.provision(
            str(tenant), str(actor), name, ["customer.read", permission], password=key
        )
        return key

    password = provision(operator, "operator", "platform.owner")
    offline = Event()
    calls = []

    def plan(org, code):
        assert org == tenant and code == "local"
        calls.append(offline.is_set())
        if offline.is_set():
            raise TimeoutError("Synthetic outage")
        return Plan(org, code, True, False, 21)

    def unused(*args):
        raise AssertionError("Unrelated service requested")

    app = create_app(verify=login, service=Customers(sessions, plan, unused, unused))
    ProductLicenses(
        PRODUCT,
        {"local": {PRODUCT: ["read", "apply", "review"]}},
        [Subscription(str(tenant), "local", "active", 0, int(time()) + 900)],
        required={
            "customer.read": "read",
            "customer.apply": "apply",
            "platform.owner": "review",
        },
    ).install(app)
    application = f"{ROOT}/tenants/{tenant}/application"
    path = application + "/review"
    app.mount("/", StaticFiles(directory=BUILD, html=True))

    @contextmanager
    def acting(origin, actor, name, permission):
        key = provision(actor, name, permission)
        token = login.local(str(tenant), name, key)["token"]
        try:
            with Client(
                base_url=origin,
                trust_env=False,
                headers={"Authorization": "Bearer " + token},
            ) as client:
                yield client
        finally:
            login.logout(token)
            assert login.resolve(token) is None

    with _loopback(app) as origin:
        with acting(origin, applicant, "applicant", "customer.apply") as client:
            response = client.post(
                application,
                json=dict(
                    company_name="Synthetic", plan_code="local", terms_accepted=True
                ),
            )
            assert response.status_code == 201
            assert client.get(path).status_code == 403

        def compete(proposal):
            with acting(origin, other, "second", "platform.owner") as client:
                reviewed = client.get(path)
                assert reviewed.status_code == 200 and reviewed.json() == proposal
                decision = dict(proposal, status="approved")
                assert client.post(path, json=decision).status_code == 200
                assert client.get(path + "/status").json() == dict(
                    decision, reviewed_by_me=True
                )
            offline.set()
            with sessions() as db:
                row = db.scalars(select(m.Application)).one()
                assert row.reviewer == other and row.applicant == applicant
                trial = db.scalars(select(m.TrialRequest)).one()
                assert trial.period_days == 21 and trial.tenant_id == tenant
                notice = db.scalars(select(m.Notification)).one()
                assert notice.user_id == applicant
                events = db.scalars(select(m.AuditLog)).all()
                assert len(events) == 2
                assert {(e.actor_user_id, e.action) for e in events} == {
                    (applicant, "customer.application.create"),
                    (other, "customer.application.approved"),
                }
            committed = snapshot(engine)
            count = len(calls)

            def unchanged():
                assert len(calls) == count and offline.is_set()
                assert snapshot(engine) == committed

            return unchanged

        yield origin, str(tenant), password, login, compete


def exercise(page, origin, tenant, password, login, compete):
    path = f"{ROOT}/tenants/{tenant}/application/review"
    token = sign_in(page, origin, ROOT, tenant, password, login)

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    with reply(page, origin, path, "GET") as read:
        button("Load application").click()
    assert read.value.status == 200
    proposal = read.value.json()
    assert proposal["status"] == "pending" and proposal["trial_days"] == 21
    button("Approve").click()
    button("Cancel").click()
    button("Approve").click()
    button("Confirm approval").wait_for()
    unchanged = compete(proposal)
    with reply(page, origin, path, "POST") as save:
        button("Confirm approval").click()
    assert save.value.status == 409
    with reply(page, origin, path + "/status", "GET") as check:
        button("Check recorded decision").click()
    assert check.value.status == 200
    assert check.value.json() == dict(proposal, status="approved", reviewed_by_me=False)
    button("Check recorded decision").wait_for(state="hidden")
    assert not button("Confirm approval").count()
    with reply(page, origin, path, "GET") as closed:
        button("Load application").click()
    assert closed.value.status == 200
    assert closed.value.json() == {"tenant_id": tenant, "status": "approved"}
    sign_out(page, origin, ROOT, token, login)
    assert not button("Load application").count()
    unchanged()


def run():
    with disposable() as (fresh, _):
        engine = fresh("customer_browser")
        auth = fresh("customer_browser_auth")
        try:
            with fixture(engine, auth) as args:
                run_local(ROOT, args, exercise, [200, 409, 200])
        finally:
            engine.dispose()
            auth.dispose()
    print(
        "Compiled Customer Operations passed conflicting approval and offline receipt"
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    run()
