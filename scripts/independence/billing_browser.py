"""Compiled Billing plan rehearsal. Only local credentials, meter and databases."""

from contextlib import contextmanager
from pathlib import Path
from secrets import token_urlsafe
from threading import Event
from time import time
from uuid import uuid4

from fastapi import Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from ithute_billing import create_app
from ithute_billing.catalog import DEFAULT_PLANS
from ithute_billing.database import draft_history, initialize, provision_drafts
from ithute_billing.models import BillingPlan, SubscriptionStatus
from ithute_billing.service import Billing
from ithute_billing.usage import Usage
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize as init_login

from .browser_controls import reply, run_local, sign_in, sign_out
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot

ROOT = "/api/v1/billing"
BUILD = Path(__file__).resolve().parents[2] / "products/billing/frontend/build/web"


@contextmanager
def fixture(engine, auth):
    tenant = uuid4()
    password = token_urlsafe(24)
    read, manage = "billing.read", "billing.manage"
    initialize(engine)
    provision_drafts(engine)
    init_login(auth, "billing")
    login = ProductLogin("billing", auth)
    login.provision(
        str(tenant), "operator", "operator", [read, manage], password=password
    )
    sessions = sessionmaker(engine)
    service = Billing(lambda *_: None)
    with sessions() as db:
        service.ensure_default_plans(db)
        base = db.scalar(select(BillingPlan).where(BillingPlan.code == "starter"))
        service.assign_subscription(db, tenant, base, SubscriptionStatus.trialing)
        candidate = BillingPlan(
            **dict(
                DEFAULT_PLANS[0],
                code="fixture",
                name="Example",
                customer_visible=True,
                lifecycle_state="sellable",
                is_active=True,
            )
        )
        db.add(candidate)
        db.flush()
        plan = candidate.id
        db.commit()
    unchanged = snapshot(engine)
    assert unchanged.pop(("billing", draft_history.name)) == []
    outage = Event()
    interrupted = Event()
    calls = []

    def meter(scope):
        assert scope == tenant
        calls.append(outage.is_set())
        if outage.is_set():
            raise TimeoutError("Synthetic meter offline")
        return Usage(scope, 1, 1, 0, 0, 0, 0, 0, 0, 0)

    app = create_app(verify=login, sessions=sessions, meter=meter, plan_drafts=True)
    ProductLicenses(
        "billing",
        {"local": {"billing": ["read", "manage"]}},
        [Subscription(str(tenant), "local", "active", 0, int(time()) + 900)],
        required={read: "read", manage: "manage"},
    ).install(app)
    path = f"{ROOT}/tenants/{tenant}/plan-draft"

    @app.middleware("http")
    async def drop_first_receipt(request, call_next):
        response = await call_next(request)
        if (
            request.method == "POST"
            and request.url.path == path
            and response.status_code == 200
            and not interrupted.is_set()
        ):
            interrupted.set()
            return Response(status_code=503, headers={"Cache-Control": "no-store"})
        return response

    def verify(revision):
        assert interrupted.is_set()
        current = snapshot(engine)
        assert len(current.pop(("billing", draft_history.name))) == revision
        assert current == unchanged
        with engine.connect() as db:
            rows = db.execute(
                select(draft_history).order_by(draft_history.c.revision)
            ).all()
        assert [(r.tenant_id, r.actor, r.revision, r.plan_id) for r in rows] == [
            (tenant, "operator", 1, plan),
            (tenant, "operator", 2, None),
        ][:revision]
        return rows[-1].review

    app.mount("/", StaticFiles(directory=BUILD, html=True))
    with _loopback(app) as origin:
        yield origin, str(tenant), password, login, outage, calls, verify


def exercise(page, origin, tenant, password, login, outage, calls, verify):
    path = f"{ROOT}/tenants/{tenant}/plan-draft"
    token = sign_in(page, origin, ROOT, tenant, password, login)

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    def request(label, method, *, endpoint=path, expected=200):
        with reply(page, origin, endpoint, method) as result:
            button(label).click()
        assert result.value.status == expected
        if expected == 200:
            return result.value.json()

    view = request("Review plan draft", "GET")
    assert view["revision"] == 0 and len(view["items"]) == 1
    option = view["items"][0]
    assert option["code"] == "fixture"
    button("Review Example (fixture)").click()
    button("Cancel").click()
    button("Review Example (fixture)").click()
    request("Save draft", "POST", expected=503)
    assert verify(1) == option["review"]
    outage.set()
    before = list(calls)
    receipt = request("Check last decision", "GET", endpoint=path + "/status")
    assert receipt["review"] == verify(1) and receipt["revision"] == 1
    assert receipt["plan_id"] == option["plan_id"] and calls == before
    button("Check last decision").wait_for(state="hidden")
    latest = request("Reload draft", "GET")
    assert latest["meter_available"] is False and latest["items"] == []
    assert latest["saved"]["code"] == option["code"] and calls == before + [True]
    button("Withdraw draft").click()
    removed = request("Confirm withdrawal", "POST")
    assert removed["revision"] == 2 and removed["plan_id"] is None
    assert removed["review"] == latest["withdraw"] == verify(2)
    assert calls == before + [True]
    button("Reload draft").wait_for()
    sign_out(page, origin, ROOT, token, login)
    assert not button("Reload draft").count()
    verify(2)


def run():
    with disposable() as (fresh, _):
        engine = fresh("billing_browser")
        auth = fresh("billing_browser_auth")
        try:
            with fixture(engine, auth) as args:
                run_local(ROOT, args, exercise, [200, 503, 200, 200])
        finally:
            engine.dispose()
            auth.dispose()
    print(
        "Compiled Billing passed interrupted save, status, offline withdrawal and sign-out"
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    run()
