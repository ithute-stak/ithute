"""Local-only proposal lifecycle, restored restricted Billing and compiled browser."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from secrets import token_hex, token_urlsafe
from threading import Barrier
from time import time
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.exc import SQLAlchemyError

from ithute_billing import create_app
from ithute_billing.catalog import DEFAULT_PLANS
from ithute_billing.catalog_proposal_terms import TERM_KEYS
from ithute_billing.database import initialize
from ithute_billing.catalog_proposals import provision
from ithute_billing.models import (BillingPlan, SubscriptionStatus, UsageSnapshot,
    BillingInvoice, InvoiceStatus, BillingPaymentEvent)
from ithute_billing.service import Billing
from ithute_shared.login import ProductLogin, initialize as init_login
from ithute_shared.licensing import ProductLicenses, Subscription

from .billing_catalog_delta import validate_delta
from .browser_controls import (enter_field, require_visible_review, reply, run_local,
    sign_in, sign_out, track_compiled_fonts, type_focused_field, verify_compiled_fonts)
from .fixture_login import fixture_login
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot

ROOT = "/api/v1/billing"
BUILD = Path(__file__).resolve().parents[2] / "products/billing/frontend/build/web"
NAME = "Reviewed internal plan"
VALUES = {"name": NAME, "monthly_minor": 12500, "mailboxes": 4,
          "domains": 2, "minimum_months": 12}


def submitted(review):
    return {"operation": "submit", "proposal_id": review["proposal_id"], "review": review["review"],
            **{k: review[k] for k in TERM_KEYS}}


def decided(review, outcome):
    return {"operation": "decide", "proposal_id": review["proposal_id"],
            "review": review["review"], "decision": outcome}


@contextmanager
def restricted(engine):
    role, password = "billing_catalog_fixture", token_hex(32)
    with engine.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{password}'")
        db.exec_driver_sql("REVOKE CONNECT ON DATABASE catalog_source, catalog_auth, catalog_other_auth FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE catalog_restored TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA billing TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA billing TO {role}")
        db.exec_driver_sql(f"GRANT INSERT ON billing.catalog_proposals_v1, billing.catalog_proposal_decisions_v1 TO {role}")
    runtime = create_engine(engine.url.set(username=role, password=password), hide_parameters=True)
    try:
        with runtime.connect() as db:
            assert db.scalar(text("SELECT current_user")) == role
            assert not db.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user"))
            assert not db.scalar(text("SELECT has_schema_privilege(current_user, 'billing', 'CREATE')"))
            for database in ("catalog_source", "catalog_auth", "catalog_other_auth"):
                assert not db.scalar(text("SELECT has_database_privilege(current_user, :database, 'CONNECT')"),
                                     {"database": database})
            for table in ("billing_plans", "tenant_subscriptions", "billing_invoices", "billing_payment_events",
                          "usage_snapshots", "catalog_proposals_v1", "catalog_proposal_decisions_v1"):
                for privilege in ("UPDATE", "DELETE", "TRUNCATE"):
                    assert not db.scalar(text("SELECT has_table_privilege(current_user, :t, :privilege)"),
                                         {"t": "billing." + table, "privilege": privilege})
                if not table.startswith("catalog_"):
                    assert not db.scalar(text("SELECT has_table_privilege(current_user, :t, 'INSERT')"),
                                         {"t": "billing." + table})
        yield runtime
    finally:
        runtime.dispose()


@contextmanager
def fixture(source, restored, auth, other_auth, pg, *, secured=False, browser=False, client_factory=TestClient):
    tenant, other = (str(uuid4()) for _ in range(2))
    rights = ["billing.read", "billing.manage"]
    passwords = {name: token_urlsafe(24) for name in ("operator", "reviewer", "peer", "foreign", "reader", "limited")}
    initialize(source)
    init_login(auth, "billing")
    security = factor = None
    if secured:
        import pyotp
        from ithute_shared.security import ProductSecurity, initialize as init_security
        factor = pyotp.random_base32()
        init_security(auth, "billing")
        security = ProductSecurity("billing", auth, secret=lambda *_: factor)
    login = ProductLogin("billing", auth, security=security)
    init_login(other_auth, "developer")
    other_login = ProductLogin("developer", other_auth)
    other_password = token_urlsafe(24)
    other_login.provision(tenant, "operator", "operator", rights, password=other_password)
    other_token = other_login.local(tenant, "operator", other_password)["token"]
    assert other_login.resolve(other_token).product == "developer"
    for name in passwords:
        scope = other if name == "foreign" else tenant
        permissions = rights if name not in ("reader", "limited") else [
            "billing.read" if name == "reader" else "billing.manage"]
        login.provision(scope, name, name, permissions, password=passwords[name])
        if security:
            security.enroll(scope, name, "fixture")

    def meter(*_):
        raise AssertionError("Internal catalog proposals must not contact a meter or payment adapter")

    committed = []
    path = f"{ROOT}/tenants/{tenant}/catalog-proposals"
    foreign_path = path.replace(tenant, other)
    def app(engine, *, enabled=True, lose=False, licensed=True):
        instance = create_app(verify=login, sessions=sessionmaker(engine), meter=meter,
                              catalog_proposals=enabled)
        ProductLicenses("billing", {"fixture": {"billing": ["read", "manage"]}},
            [Subscription(scope, "fixture", "active", 0, int(time()) + 1500 if licensed else 2)
             for scope in (tenant, other)],
            required={"billing.read": "read", "billing.manage": "manage"}).install(instance)
        if lose:
            @instance.middleware("http")
            async def interrupted(request, call_next):
                response = await call_next(request)
                if request.method == "POST" and request.url.path == path and response.status_code == 200:
                    committed.append(200)
                    return JSONResponse({"detail": "Synthetic unavailable reply"}, status_code=503)
                return response
        return instance

    with sessionmaker(source)() as db:
        service = Billing(lambda *_: None)
        service.ensure_default_plans(db)
        base = db.scalar(select(BillingPlan).where(BillingPlan.code == "starter"))
        for scope in (tenant, other):
            subscription = service.assign_subscription(db, UUID(scope), base, SubscriptionStatus.trialing)
            db.flush()
            usage = UsageSnapshot(tenant_id=UUID(scope), mailboxes=1, domains=1,
                                  storage_bytes=128, period_start=subscription.current_period_start,
                                  period_end=subscription.current_period_end)
            db.add(usage)
            db.flush()
            invoice = BillingInvoice(tenant_id=UUID(scope), subscription_id=subscription.id,
                usage_snapshot_id=usage.id, invoice_number="fixture-" + scope,
                currency="LSL", subtotal_minor=100, total_minor=100, status=InvoiceStatus.draft,
                period_start=subscription.current_period_start, period_end=subscription.current_period_end)
            db.add(invoice)
            db.flush()
            # Unverified synthetic record only: no real provider interaction, payment or transfer.
            db.add(BillingPaymentEvent(provider="fixture", event_id="fixture-" + scope,
                event_type="synthetic.unverified", payload_hash="0"*64, signature_valid=False,
                processed=False, tenant_id=UUID(scope), invoice_id=invoice.id))
        candidate = BillingPlan(**dict(DEFAULT_PLANS[0], code="fixture", name="Fixture catalog",
            customer_visible=True, lifecycle_state="sellable", is_active=True))
        db.add(candidate)
        db.flush()
        ident = str(candidate.id)
        db.commit()
    terms = {**VALUES, "source_plan_id": ident}
    before = snapshot(source)
    headers = {}
    with client_factory(app(source, enabled=False)) as c:
        for name, password in passwords.items():
            response = fixture_login(c, ROOT + "/auth/login", {
                "tenant": other if name == "foreign" else tenant, "username": name, "password": password},
                seed=factor)
            headers[name] = {"Authorization": "Bearer " + response.json()["token"]}
        assert c.get(path, headers=headers["operator"]).status_code == 404
    with client_factory(app(source)) as c:
        assert c.get(path, headers=headers["operator"]).status_code == 503
    assert snapshot(source) == before
    provision(source)
    original = snapshot(source)
    assert original == {**before, ("billing", "catalog_proposals_v1"): [],
                        ("billing", "catalog_proposal_decisions_v1"): []}
    try:
        provision(source)
    except SQLAlchemyError:
        pass
    else:
        raise AssertionError("Repeated provision unexpectedly succeeded")
    assert snapshot(source) == original

    def preview(c, values, who="operator", endpoint=path):
        response = c.get(endpoint + "/preview", params=values, headers=headers[who])
        assert response.status_code == 200, response.status_code
        result = response.json()
        assert all(result[k] == v for k, v in values.items())
        assert result["commercial_effect"] is False
        return result

    def status(c, item, who="operator", endpoint=path):
        return c.get(endpoint + "/receipt", params={"proposal_id": item["proposal_id"]}, headers=headers[who])

    def post(c, payload, who="operator", endpoint=path):
        return c.post(endpoint, json=payload, headers=headers[who])

    # Seed actual earlier source decisions and a second tenant through local API.
    with client_factory(app(source)) as c:
        prior = preview(c, terms | {"name": "Prior internal proposal"})
        foreign = preview(c, terms | {"name": "Foreign internal proposal"}, "foreign", foreign_path)
        for item, who, endpoint in ((prior, "operator", path), (foreign, "foreign", foreign_path)):
            assert post(c, submitted(item), who, endpoint).status_code == 200
        assert post(c, decided(prior, "rejected"), "reviewer").status_code == 200
        assert status(c, prior).json()["status"] == "rejected"
    original = snapshot(source)
    source_snapshot = original
    pg("pg_dump", "-Fc", "--schema=billing", "-f", "billing-catalog.dump", "catalog_source")
    pg("pg_restore", "-e", "-1", "-d", "catalog_restored", "billing-catalog.dump")
    assert snapshot(restored) == original

    with restricted(restored) as runtime:
        with client_factory(app(runtime, licensed=False)) as c:
            assert c.get(path, headers=headers["operator"]).status_code == 403
        with client_factory(app(runtime)) as c:
            check = preview(c, terms)
            assert status(c, check).status_code == 404
            assert c.get(path, headers={}).status_code == 401
            foreign_product = {"Authorization": "Bearer " + other_token}
            assert c.get(path, headers=foreign_product).status_code == 401
            assert c.post(path, json=submitted(check), headers=foreign_product).status_code == 401
            for who in ("reader", "limited", "foreign"):
                assert c.get(path, headers=headers[who]).status_code == 403
                assert post(c, submitted(check), who).status_code == 403
            assert status(c, foreign).status_code == 404
            assert status(c, prior, "foreign", foreign_path).status_code == 404
            assert c.get(path + "/preview", params=terms | {"monthly_minor": -1}, headers=headers["operator"]).status_code == 422
            assert post(c, submitted(check) | {"monthly_minor": 99999}).status_code == 409
            assert post(c, submitted(check) | {"monthly_minor": True}).status_code == 422
            assert post(c, submitted(check) | {"proposal_id": str(uuid4())}).status_code == 409
            assert post(c, submitted(check), "reviewer").status_code == 409
            assert snapshot(restored) == original

            if not browser:
                # Race submit and race opposing decisions. The immutable winning
                # event must be exactly the one returned on every later read.
                race = preview(c, terms | {"name": "Concurrent internal proposal"})
                barrier = Barrier(2)
                def submit_race(_):
                    barrier.wait(10)
                    return post(c, submitted(race))
                with ThreadPoolExecutor(2) as pool:
                    replies = list(pool.map(submit_race, range(2)))
                assert all(r.status_code == 200 and r.json() == replies[0].json() for r in replies)
                assert post(c, decided(race, "approved")).status_code == 403
                barrier = Barrier(2)
                def race_decision(pair):
                    who, outcome = pair
                    barrier.wait(10)
                    return post(c, decided(race, outcome), who)
                with ThreadPoolExecutor(2) as pool:
                    results = list(pool.map(race_decision, [("reviewer", "approved"), ("peer", "rejected")]))
                assert sorted(x.status_code for x in results) == [200, 409]
                winner = next(x.json() for x in results if x.status_code == 200)
                assert status(c, race).json() == winner
                assert post(c, decided(race, winner["status"]), winner["reviewer"]).json() == winner
                assert post(c, decided(race, "approved" if winner["status"] == "rejected" else "rejected"),
                            winner["reviewer"]).status_code == 409
                validate_delta(original, snapshot(restored), [race],
                    [{"tenant_id": tenant, "proposal_id": race["proposal_id"], "review": race["review"],
                      "reviewer": winner["reviewer"], "outcome": winner["status"]}])
                original = snapshot(restored)

                # A late persistence failure leaves the proposal pending and
                # every original catalog/subscription/financial record unchanged.
                before_rollback = original
                rejected = preview(c, terms | {"name": "Rollback internal proposal"})
                assert post(c, submitted(rejected)).status_code == 200
                before_failure = snapshot(restored)
                with restored.begin() as db:
                    db.exec_driver_sql("ALTER TABLE billing.catalog_proposal_decisions_v1 ADD CONSTRAINT fixture_decline "
                        f"CHECK (proposal_id <> '{rejected['proposal_id']}'::uuid)")
                try:
                    assert post(c, decided(rejected, "approved"), "reviewer").status_code == 503
                    assert status(c, rejected).json()["status"] == "pending"
                    assert snapshot(restored) == before_failure
                finally:
                    with restored.begin() as db:
                        db.exec_driver_sql("ALTER TABLE billing.catalog_proposal_decisions_v1 DROP CONSTRAINT fixture_decline")
                assert post(c, decided(rejected, "rejected"), "reviewer").status_code == 200
                original = snapshot(restored)
                validate_delta(before_rollback, original, [rejected], [{
                    "tenant_id": tenant, "proposal_id": rejected["proposal_id"], "review": rejected["review"],
                    "reviewer": "reviewer", "outcome": "rejected"}])

                before_stale = original
                stale = preview(c, terms | {"name": "Changed source proposal"})
                assert post(c, submitted(stale)).status_code == 200
                stale_baseline = snapshot(restored)
                with restored.begin() as db:
                    db.execute(text("UPDATE billing.billing_plans SET name=:name WHERE id=:id"),
                               {"name": "Revised fixture catalog", "id": UUID(ident)})
                try:
                    assert post(c, decided(stale, "approved"), "reviewer").status_code == 409
                    assert status(c, stale).json()["status"] == "pending"
                finally:
                    with restored.begin() as db:
                        db.execute(text("UPDATE billing.billing_plans SET name=:name WHERE id=:id"),
                                   {"name": "Fixture catalog", "id": UUID(ident)})
                assert snapshot(restored) == stale_baseline
                assert post(c, decided(stale, "rejected"), "reviewer").status_code == 200
                original = snapshot(restored)
                validate_delta(before_stale, original, [stale], [{
                    "tenant_id": tenant, "proposal_id": stale["proposal_id"], "review": stale["review"],
                    "reviewer": "reviewer", "outcome": "rejected"}])

        instance = app(runtime, lose=True)
        if browser:
            verify_compiled_fonts(BUILD)
            instance.mount("/", StaticFiles(directory=BUILD, html=True))
        with _loopback(instance) as origin:
            with client_factory(instance) as c:
                reviewed = preview(c, terms)
                # Check exact old source and restored history before either commit.
                assert status(c, prior).json()["status"] == "rejected"
                assert status(c, foreign, "foreign", foreign_path).json()["status"] == "pending"
                baseline = snapshot(restored)
                def verify(result, state):
                    assert result["status"] == state and result["commercial_effect"] is False
                    assert all(result[k] == v for k, v in reviewed.items())
                    events = [] if state == "pending" else [{
                        "tenant_id": tenant, "proposal_id": reviewed["proposal_id"],
                        "review": reviewed["review"], "reviewer": "reviewer", "outcome": state}]
                    validate_delta(baseline, snapshot(restored), [reviewed], events)
                    assert len(committed) == (1 if state == "pending" else 2)
                    assert snapshot(source) == source_snapshot
                if browser:
                    yield origin, tenant, passwords, login, reviewed, verify
                else:
                    assert post(c, submitted(reviewed)).status_code == 503
                    pending = status(c, reviewed).json()
                    verify(pending, "pending")
                    assert post(c, decided(reviewed, "approved")).status_code == 403
                    assert post(c, decided(reviewed, "approved"), "reviewer").status_code == 503
                    final = status(c, reviewed, "reviewer").json()
                    verify(final, "approved")
                    yield None
        for name, header in headers.items():
            token = header["Authorization"].split()[1]
            login.logout(token)
            assert login.resolve(token) is None
        other_login.logout(other_token)
        assert other_login.resolve(other_token) is None


def exercise(page, origin, tenant, passwords, login, reviewed, verify):
    path = f"{ROOT}/tenants/{tenant}/catalog-proposals"
    page.set_viewport_size({"width": 480, "height": 2100})
    fonts = track_compiled_fonts(page, origin)
    def button(label):
        return page.get_by_role("button", name=label, exact=True)
    def get(label, endpoint):
        with page.expect_response(lambda r: urlsplit(r.url).path == endpoint and r.request.method == "GET") as response:
            button(label).click()
        assert response.value.status == 200
        return response.value.json()
    def finish(label, state):
        with reply(page, origin, path, "POST") as response:
            button(label).click()
        assert response.value.status == 503
        row = get("Check proposal receipt", path + "/receipt")
        verify(row, state)
        return row
    tokens = sign_in(page, origin, ROOT, tenant, passwords["operator"], login)
    get("Load catalog proposals", path)
    button("Propose terms from Fixture catalog (fixture)").click()
    # Use a real first-field click and keyboard traversal, settling each actual
    # focused editor and verifying whole typed synthetic values.
    enter_field(page, page.locator('flt-semantics input[aria-label^="Proposed plan name"]'),
                NAME, obscured=False)
    for value in (12500, 4, 2, 12):
        page.keyboard.press("Tab")
        type_focused_field(page, str(value))
    preview = get("Review proposed terms", path + "/preview")
    assert preview == reviewed
    require_visible_review(page, button("Submit internal proposal"),
        (NAME + " · LSL 12500 minor units", "4 mailboxes · 2 domains · 12 months"))
    finish("Submit internal proposal", "pending")
    sign_out(page, origin, ROOT, tokens, login)
    tokens = sign_in(page, origin, ROOT, tenant, passwords["reviewer"], login, username="reviewer")
    get("Load catalog proposals", path)
    button("Review approval for " + NAME).click()
    require_visible_review(page, button("Confirm approved"),
        (NAME + " · LSL 12500 minor units", "4 mailboxes · 2 domains · 12 months"))
    final = finish("Confirm approved", "approved")
    sign_out(page, origin, ROOT, tokens, login)
    tokens = sign_in(page, origin, ROOT, tenant, passwords["operator"], login)
    get("Load catalog proposals", path)
    enter_field(page, page.locator('flt-semantics input[aria-label^="Proposal receipt reference"]'),
                reviewed["proposal_id"], obscured=False)
    assert get("Check proposal receipt", path + "/receipt") == final
    require_visible_review(page, button("Check proposal receipt"),
        (NAME + " · LSL 12500 minor units", "4 mailboxes · 2 domains · 12 months"))
    verify(final, "approved")
    sign_out(page, origin, ROOT, tokens, login)
    assert not button("Check proposal receipt").count()
    fonts()


def run(browser, *, client_factory=TestClient):
    for secured in ((False,) if browser else (False, True)):
        with disposable() as (fresh, pg):
            engines = [fresh("catalog_" + n) for n in ("source", "restored", "auth", "other_auth")]
            try:
                with fixture(*engines, pg, secured=secured, browser=browser, client_factory=client_factory) as state:
                    if browser:
                        run_local(ROOT, state, exercise, [200, 503, 200, 200, 503, 200, 200, 200])
            finally:
                for engine in engines:
                    engine.dispose()
    print("Synthetic Billing proposal lifecycle, whole-table reconciliation and scoped receipt passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--http-only", action="store_true")
    if not __debug__:
        raise RuntimeError("Assertions required")
    run(not parser.parse_args().http_only)
