"""Reviewed synthetic local trial enrollment and cancellation after disposable restore."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from secrets import token_hex, token_urlsafe
from threading import Barrier
from time import time
from uuid import UUID, uuid4

from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from ithute_billing import create_app
from ithute_billing.catalog import DEFAULT_PLANS
from ithute_billing.database import initialize
from ithute_billing.models import BillingPlan, SubscriptionStatus, TenantSubscription
from ithute_billing.service import Billing
from ithute_billing.trial_enrollment import provision
from ithute_billing.trial_policy import PROVIDER, TrialOffers, verify_receipt
from ithute_billing.usage import Usage
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize as initialize_login
from ithute_shared.security import ProductSecurity, initialize as initialize_security
from .fixture_login import configured_fixture_login, fixture_login
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .workload_archive import validate_partial_snapshot

ROOT = "/api/v1/billing"
PLAN = "Synthetic 14-day evaluation"
BUILD = Path(__file__).resolve().parents[2] / "products/billing/frontend/build/web"
HISTORY = ("billing", "local_trial_history_v1")
SUBSCRIPTIONS = ("billing", "tenant_subscriptions")


def checked(response, status=200):
    assert response.status_code == status, (response.request.method, response.request.url.path, response.status_code)
    if status == 200:
        assert "no-store" in response.headers["cache-control"]
    return response.json()


def path(tenant):
    return f"{ROOT}/tenants/{tenant}/trial-enrollment"


def payload(review):
    result = dict(operation=review["operation"], review=review["review"])
    if result["operation"] == "start":
        result["plan_id"] = review["plan_id"]
    return result


def read_receipt(client, scope, headers, review):
    result = checked(client.get(scope+"/receipt", headers=headers,
        params={"operation": review["operation"], "review_id": review["review"]}))
    assert all(result[k] == v for k, v in review.items())
    return verify_receipt(result)


def records(rows):
    return [json.loads(row) for row in rows]


def delta(before, after, tenant, start, cancel=None):
    """All other tables/tenants untouched; exactly one new subscription and 1/2 receipts."""
    assert before.keys() == after.keys()
    for table in before.keys() - {HISTORY, SUBSCRIPTIONS}:
        assert before[table] == after[table], table
    old = records(before[SUBSCRIPTIONS])
    new = records(after[SUBSCRIPTIONS])
    assert not any(row["tenant_id"] == str(tenant) for row in old)
    added = [row for row in new if row["tenant_id"] == str(tenant)]
    assert len(added) == 1
    assert [row for row in new if row["tenant_id"] != str(tenant)] == old
    sub = added[0]
    assert (sub["id"], sub["plan_id"], sub["provider"], sub["tenant_id"]) == (
        start["subscription_id"], start["plan_id"], PROVIDER, str(tenant))
    assert datetime.fromisoformat(sub["current_period_start"]) == datetime.fromisoformat(start["start"])
    assert datetime.fromisoformat(sub["current_period_end"]) == datetime.fromisoformat(start["end"])
    assert sub["status"] == ("canceled" if cancel else "trialing")
    assert sub["cancel_at_period_end"] is False
    for key in ("base_plan_id", "pending_plan_id", "pending_plan_effective_at",
                "provider_customer_id", "provider_subscription_id", "past_due_since", "grace_ends_at"):
        assert sub[key] is None
    old_history, new_history = records(before[HISTORY]), records(after[HISTORY])
    assert [r for r in new_history if r["tenant_id"] != str(tenant)] == old_history
    entries = [r for r in new_history if r["tenant_id"] == str(tenant)]
    assert {r["operation"]: r["snapshot"] for r in entries} == (
        {"start": start, "cancel": cancel} if cancel else {"start": start})
    return sub


@contextmanager
def restricted(engine):
    assert engine.url.host == "127.0.0.1" and engine.url.database == "trial_enrollment_restore"
    role, secret = "trial_enrollment_fixture", token_hex(32)
    with engine.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{secret}'")
        db.exec_driver_sql("REVOKE CONNECT ON DATABASE trial_enrollment_source, trial_enrollment_auth, trial_enrollment_cross, trial_enrollment_partial FROM PUBLIC")
        db.exec_driver_sql("REVOKE CONNECT ON DATABASE trial_enrollment_restore FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE trial_enrollment_restore TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA billing TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA billing TO {role}")
        db.exec_driver_sql(f"GRANT INSERT ON billing.tenant_subscriptions, billing.local_trial_history_v1 TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (status, updated_at) ON billing.tenant_subscriptions TO {role}")
    runtime = create_engine(engine.url.set(username=role, password=secret), hide_parameters=True)
    try:
        with runtime.connect() as db:
            assert not db.scalar(text("SELECT rolsuper OR rolcreatedb OR rolcreaterole FROM pg_roles WHERE rolname=current_user"))
            assert not db.scalar(text("SELECT has_schema_privilege(current_user, 'billing', 'CREATE')"))
            for name in ("trial_enrollment_source", "trial_enrollment_auth", "trial_enrollment_cross", "trial_enrollment_partial"):
                assert not db.scalar(text("SELECT has_database_privilege(current_user,:name,'CONNECT')"), {"name": name})
            for table in ("billing_plans", "tenant_subscriptions", "usage_snapshots", "billing_invoices",
                          "billing_payment_events", "local_trial_history_v1"):
                for right in ("UPDATE", "DELETE", "TRUNCATE"):
                    assert not db.scalar(text("SELECT has_table_privilege(current_user,:t,:r)"),
                                         {"t": "billing."+table, "r": right})
                if table not in ("tenant_subscriptions", "local_trial_history_v1"):
                    assert not db.scalar(text("SELECT has_table_privilege(current_user,:t,'INSERT')"),
                                         {"t": "billing."+table})
            for column in ("tenant_id", "plan_id", "current_period_start", "current_period_end", "provider", "id"):
                assert not db.scalar(text("SELECT has_column_privilege(current_user,'billing.tenant_subscriptions',:c,'UPDATE')"),
                                     {"c": column})
        yield runtime
    finally:
        runtime.dispose()


def app(engine, login, policy, tenants, meter, *, licensed=True, browser=False):
    api = create_app(verify=login, sessions=sessionmaker(engine), meter=meter, trial_offers=policy,
                     local_only=meter is None)
    ProductLicenses("billing", {"local": {"billing": ["read", "manage"]}},
        [Subscription(str(t), "local", "active" if licensed else "canceled", 0, int(time())+1800)
         for t in tenants], required={"billing.read": "read", "billing.manage": "manage"}).install(api)

    @api.middleware("http")
    async def simulated_reply(request, call_next):
        response = await call_next(request)
        if request.method == "POST" and request.url.path.endswith("/trial-enrollment") and response.status_code == 200 and (
                browser or request.headers.get("x-fixture-lost") == "yes"):
            return JSONResponse({"detail": "Synthetic unavailable reply"}, status_code=503,
                                headers={"Cache-Control": "private, no-store"})
        return response

    if browser:
        api.mount("/", StaticFiles(directory=BUILD, html=True), name="web")
    return api


def run(secured, *, browser=False, client_factory=TestClient):
    if secured and browser:
        raise ValueError("Browser uses separate unsecured local mode")
    with disposable() as (fresh, pg):
        source, restored, auth, other_auth, partial = [fresh("trial_enrollment_"+x)
            for x in ("source", "restore", "auth", "cross", "partial")]
        engines = (source, restored, auth, other_auth, partial)
        try:
            initialize(source)
            provision(source)
            initialize_login(auth, "billing")
            initialize_login(other_auth, "hardware")
            tenant, historical, legacy, foreign = [uuid4() for _ in range(4)]
            tenants = (tenant, historical, legacy, foreign)
            seed = None
            security = None
            if secured:
                import pyotp
                initialize_security(auth, "billing")
                seed = pyotp.random_base32()
                security = ProductSecurity("billing", auth, secret=lambda *_: seed)
            login = configured_fixture_login("billing", auth, security=security)
            foreign_login = ProductLogin("hardware", other_auth)
            actor = {}
            for name, scope, rights in (
                ("writer", tenant, ["billing.read", "billing.manage"]),
                ("reviewer", tenant, ["billing.read", "billing.manage"]),
                ("reader", tenant, ["billing.read"]),
                ("history", historical, ["billing.read", "billing.manage"]),
                ("legacy", legacy, ["billing.read", "billing.manage"]),
                ("foreign", foreign, ["billing.read", "billing.manage"]),
            ):
                subject, password = str(uuid4()), token_urlsafe(24)
                login.provision(str(scope), subject, name, rights, password=password)
                if secured:
                    security.enroll(str(scope), subject, "fixture")
                actor[name] = (scope, subject, password)
            cross_password = token_urlsafe(24)
            foreign_login.provision(str(tenant), str(uuid4()), "cross", ["hardware.read"], password=cross_password)
            cross = foreign_login.local(str(tenant), "cross", cross_password)
            cross_header = {"Authorization": "Bearer "+cross["token"]}

            calls = []
            offline = False
            used = 0
            def meter(scope):
                calls.append(scope)
                if offline:
                    raise TimeoutError("Synthetic meter unavailable")
                return Usage(scope, used, 0, 0, 0, 0, 0, 0, 0, 0)

            def signin(client, name):
                scope, subject, password = actor[name]
                result = fixture_login(client, ROOT+"/auth/login",
                    dict(tenant=str(scope), username=name, password=password), seed=seed)
                headers = {"Authorization": "Bearer "+result.json()["token"]}
                current = checked(client.get(ROOT+"/session", headers=headers))
                assert (current["product"], current["tenant"]) == ("billing", str(scope))
                assert login.resolve(result.json()["token"]).subject == subject
                return headers

            with sessionmaker(source)() as db:
                service = Billing(lambda *_: (_ for _ in ()).throw(AssertionError("Unexpected legacy meter")))
                service.ensure_default_plans(db)
                free = BillingPlan(**dict(DEFAULT_PLANS[0], code="fixture-eval", name=PLAN,
                    monthly_price_minor=0, annual_price_minor=None, setup_fee_minor=0,
                    minimum_term_months=0, price_from=False, allow_metered_overages=False,
                    overage_mailbox_minor=0, overage_domain_minor=0, overage_storage_gb_minor=0,
                    overage_api_key_minor=0, overage_hosted_project_minor=0,
                    overage_hosting_storage_gb_minor=0, overage_database_minor=0,
                    overage_database_storage_gb_minor=0, overage_source_storage_gb_minor=0,
                    included_mailboxes=4, included_domains=2,
                    customer_visible=True, lifecycle_state="sellable", is_active=True))
                db.add(free); db.commit()
                ident = free.id
                paid = db.scalar(select(BillingPlan).where(BillingPlan.code == "starter"))
                legacy_sub = service.assign_subscription(db, legacy, paid, SubscriptionStatus.active)
                assert legacy_sub.id is not None
            policy = TrialOffers({t: {ident: 14} for t in (tenant, historical, legacy)})
            with client_factory(app(source, login, policy, tenants, meter)) as client:
                h = signin(client, "history")
                scope = path(historical)
                prior = checked(client.get(scope+"/preview", headers=h, params={"operation": "start", "plan_id": str(ident)}))
                old = checked(client.post(scope, headers=h, json=payload(prior)))
                old_cancel = checked(client.get(scope+"/preview", headers=h, params={"operation":"cancel"}))
                past = checked(client.post(scope, headers=h, json=payload(old_cancel)))
                assert old["subscription_id"] == past["subscription_id"]
                assert client.post(ROOT+"/auth/logout", headers=h).status_code == 200
            before = snapshot(source)
            assert len(before[HISTORY]) == 2
            pg("pg_dump", "-Fc", "--schema=billing", "-f", "trial-enrollment.dump", "trial_enrollment_source")
            pg("pg_restore", "-e", "-1", "-d", "trial_enrollment_restore", "trial-enrollment.dump")
            assert snapshot(restored) == before
            pg("pg_dump", "-Fc", "--schema=billing", "--exclude-table-data=billing.local_trial_history_v1",
               "-f", "trial-incomplete.dump", "trial_enrollment_source")
            pg("pg_restore", "-e", "-1", "-d", "trial_enrollment_partial", "trial-incomplete.dump")
            validate_partial_snapshot(before, snapshot(partial), HISTORY)
            with restricted(restored) as runtime:
                api = app(runtime, login, policy, tenants, meter, browser=browser)
                if browser:
                    from .billing_trial_enrollment_browser import exercise_browser
                    with _loopback(api) as origin:
                        start, cancel = exercise_browser(origin, tenant, actor["writer"][2], login, ident)
                    delta(before, snapshot(restored), tenant, start, cancel)
                else:
                    with client_factory(api) as client:
                        scope = path(tenant)
                        assert client.get(scope).status_code == 401
                        headers = signin(client, "writer")
                        reviewer = signin(client, "reviewer")
                        reader = signin(client, "reader")
                        other = signin(client, "foreign")
                        legacy_h = signin(client, "legacy")
                        for denied in (reader, other, cross_header):
                            assert client.get(scope, headers=denied).status_code in (401, 403)
                        assert client.get(path(legacy), headers=legacy_h).json()["state"] == "unavailable"
                        assert client.get(path(legacy)+"/preview", headers=legacy_h,
                            params={"operation": "start", "plan_id": str(ident)}).status_code == 409
                        assert client.get(path(foreign), headers=other).json()["options"] == []
                        with client_factory(app(runtime, login, policy, tenants, meter, licensed=False)) as expired:
                            assert expired.get(scope, headers=headers).status_code == 403
                        disabled = create_app(verify=login, sessions=sessionmaker(runtime), meter=meter)
                        with client_factory(disabled) as no_feature:
                            assert no_feature.get(scope, headers=headers).status_code == 404
                        listing = checked(client.get(scope, headers=headers))
                        assert listing["options"] == [{"plan_id": str(ident), "name": PLAN, "code": "fixture-eval", "days": 14}]
                        query = {"operation": "start", "plan_id": str(ident)}
                        offline = True
                        assert client.get(scope+"/preview", headers=headers, params=query).status_code == 503
                        offline = False
                        # Exercise a separate native assembly with no meter
                        # callback at all, not a successful zero-usage stub.
                        with client_factory(app(runtime, login, policy, tenants, None)) as disconnected:
                            assert checked(disconnected.get(scope, headers=headers)) == listing
                            for endpoint in ("summary", "plan-comparison", "entitlements/mailbox"):
                                denied = disconnected.get(f"{ROOT}/tenants/{tenant}/{endpoint}", headers=headers)
                                assert denied.status_code == 503 and "no-store" in denied.headers["cache-control"]
                            denied = disconnected.get(scope+"/preview", headers=headers, params=query)
                            assert denied.status_code == 503 and "no-store" in denied.headers["cache-control"]
                            for auth_header in (reader, other, cross_header):
                                assert disconnected.get(scope, headers=auth_header).status_code in (401, 403)
                            for endpoint in ("invoices", "payments"):
                                route = f"{ROOT}/tenants/{legacy}/{endpoint}"
                                assert checked(disconnected.get(route, headers=legacy_h)) == checked(client.get(route, headers=legacy_h))
                            route = f"{ROOT}/tenants/{legacy}/trial-review"
                            disconnected_period = checked(disconnected.get(route, headers=legacy_h))
                            connected_period = checked(client.get(route, headers=legacy_h))
                            assert datetime.fromisoformat(disconnected_period.pop("checked")).tzinfo
                            assert datetime.fromisoformat(connected_period.pop("checked")).tzinfo
                            assert disconnected_period == connected_period == dict(
                                tenant_id=str(legacy), state="not_trial", start=None, end=None)
                            assert snapshot(restored) == before
                        with client_factory(app(runtime, login, policy, tenants, None, licensed=False)) as disconnected_expired:
                            assert disconnected_expired.get(scope, headers=headers).status_code == 403
                        first = checked(client.get(scope+"/preview", headers=headers, params=query))
                        used = 1
                        assert client.post(scope, headers=headers, json=payload(first)).status_code == 409
                        used = 0
                        assert snapshot(restored) == before

                        def late_failure(*_):
                            raise SQLAlchemyError("Synthetic late insert failure")
                        event.listen(TenantSubscription, "before_insert", late_failure)
                        try:
                            assert client.post(scope, headers=headers, json=payload(first)).status_code == 503
                        finally:
                            event.remove(TenantSubscription, "before_insert", late_failure)
                        assert snapshot(restored) == before

                        different = checked(client.get(scope+"/preview", headers=reviewer, params=query))
                        gate = Barrier(2)
                        def race(pair):
                            h, value = pair
                            with client_factory(api) as other_client:
                                gate.wait(timeout=10)
                                res = other_client.post(scope, headers={**h, "x-fixture-lost": "yes"}, json=payload(value))
                                return res.status_code
                        with ThreadPoolExecutor(max_workers=2) as pool:
                            outcomes = list(pool.map(race, [(headers, first), (reviewer, different)]))
                        assert sorted(outcomes) == [409, 503], outcomes
                        winner, lost = (headers, first) if outcomes[0] == 503 else (reviewer, different)
                        loser = (reviewer, different) if outcomes[0] == 503 else (headers, first)
                        start = read_receipt(client, scope, winner, lost)
                        assert client.post(scope, headers=winner, json=payload(lost)).json() == start
                        assert client.post(scope, headers=loser[0], json=payload(loser[1])).status_code == 409
                        assert client.get(scope+"/receipt", headers=loser[0],
                            params={"operation":"start","review_id":start["review"]}).status_code == 404
                        stored = snapshot(restored)
                        started_sub = delta(before, stored, tenant, start)
                        entitlement = f"{ROOT}/tenants/{tenant}/entitlements/mailbox"
                        assert checked(client.get(entitlement, headers=headers))["allowed"] is True
                        with restored.begin() as db:
                            original_stamp = db.scalar(select(BillingPlan.updated_at).where(BillingPlan.id == ident))
                            db.execute(BillingPlan.__table__.update().where(BillingPlan.id == ident)
                                       .values(monthly_price_minor=999))
                        assert checked(client.get(entitlement, headers=headers))["allowed"] is False
                        assert read_receipt(client, scope, winner, lost) == start
                        with restored.begin() as db:
                            db.execute(BillingPlan.__table__.update().where(BillingPlan.id == ident)
                                       .values(monthly_price_minor=0, updated_at=original_stamp))
                        assert snapshot(restored) == stored
                        assert checked(client.get(entitlement, headers=headers))["allowed"] is True
                        # A local trial cannot be invoiced or renewed through the shared service.
                        with sessionmaker(runtime)() as db:
                            svc = Billing(lambda *_: (_ for _ in ()).throw(AssertionError("Unexpected meter")))
                            sub = svc.get_subscription(db, tenant)
                            for action in (lambda: svc.generate_invoice(db, tenant),
                                           lambda: svc.mark_subscription_active(db, sub),
                                           lambda: svc.mark_past_due(db, sub),
                                           lambda: svc.assign_subscription(db, tenant, db.get(BillingPlan, ident), SubscriptionStatus.active),
                                           lambda: svc.process_payment_event(
                                               db, "synthetic", "trial-blocked", "payment.succeeded",
                                               {"tenant_id":str(tenant)}, b"synthetic-fixture-only", True)):
                                try: action()
                                except ValueError: db.rollback()
                                else: raise AssertionError("Standalone trial was converted or charged")
                        assert snapshot(restored) == stored
                        with sessionmaker(runtime)() as db:
                            svc = Billing(lambda _,scope: meter(scope).metrics())
                            assert svc.entitlement_decision(db, tenant, "mailbox",
                                now=datetime.fromisoformat(start["start"]))["allowed"] is True
                            assert svc.entitlement_decision(db, tenant, "mailbox",
                                now=datetime.fromisoformat(start["end"]))["allowed"] is False
                        assert snapshot(restored) == stored
                        # Meter outage does not prevent read-only reconciliation or cancellation.
                        offline = True
                        n = len(calls)
                        assert read_receipt(client, scope, winner, lost) == start
                        cancel_review = checked(client.get(scope+"/preview", headers=reviewer, params={"operation":"cancel"}))
                        assert cancel_review["prior"] == start["receipt_digest"]
                        with client_factory(app(runtime, login, policy, tenants, None)) as disconnected:
                            assert read_receipt(disconnected, scope, winner, lost) == start
                            assert disconnected.post(scope, headers={**reviewer,"x-fixture-lost":"yes"},
                                                     json=payload(cancel_review)).status_code == 503
                            cancel = read_receipt(disconnected, scope, reviewer, cancel_review)
                            assert disconnected.post(scope, headers=reviewer, json=payload(cancel_review)).json() == cancel
                            assert disconnected.get(scope+"/receipt", headers=other,
                                params={"operation":"cancel","review_id":cancel["review"]}).status_code == 403
                        assert read_receipt(client, scope, reviewer, cancel_review) == cancel
                        assert client.post(scope, headers=reviewer, json=payload(cancel_review)).json() == cancel
                        assert len(calls) == n
                        after = snapshot(restored)
                        canceled_sub = delta(before, after, tenant, start, cancel)
                        assert {k:v for k,v in canceled_sub.items() if k not in ("status","updated_at")} == {
                            k:v for k,v in started_sub.items() if k not in ("status","updated_at")}
                        offline = False
                        assert read_receipt(client, scope, reviewer, cancel_review) == cancel
                        assert checked(client.get(entitlement, headers=headers))["allowed"] is False
                        assert client.get(scope+"/preview", headers=headers, params=query).status_code == 409
                        assert client.post(ROOT+"/auth/logout", headers=headers).status_code == 200
                        assert client.get(scope, headers=headers).status_code == 401
                        assert snapshot(restored) == after
                        print(f"Billing explicit absent meter: historical receipts and local trial cancellation reconciled after recovery; security={secured}", flush=True)
                assert snapshot(source) == before
            print(f"Billing local trial actual restricted restored workflow passed; security={secured}, browser={browser}, "
                  "prior history retained, one new start and cancellation, no invoices or payments", flush=True)
        finally:
            for engine in engines:
                engine.dispose()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", action="store_true")
    args = parser.parse_args()
    if args.browser:
        run(False, browser=True)
    else:
        for secured in (False, True):
            run(secured)
