"""Rehearse local manual order requests and exact receipts, using only disposable stores.

No real registrar, DNS, payment, provider calls, production data or dispatch.
The only provider here is an explicitly disconnected synthetic plan adapter.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from secrets import token_hex, token_urlsafe
from threading import Barrier, Event
from time import time
from types import SimpleNamespace
from urllib.parse import urlsplit, parse_qs
from uuid import UUID, uuid4

from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from httpx import Client
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker
from ithute_domains import create_app
from ithute_domains import storage as m
from ithute_domains.service import Domains, Package, RegistrarReceipt, reconcile_order
from ithute_shared.licensing import ProductLicenses, Subscription
from .fixture_login import configured_fixture_login
from ithute_shared.login import initialize as initialize_login

from .browser_controls import (
    enter_field, replace_focused_field, reply, require_visible_review, run_local, sign_in, sign_out,
    track_compiled_fonts, verify_compiled_fonts,
)
from .measure_tenant_sessions import _loopback
from .domain_order_delta import order_delta
from .rehearse import disposable, snapshot

PRODUCT = "domains"
ROOT = "/api/v1/" + PRODUCT
BUILD = Path(__file__).resolve().parents[2] / "products/domains/frontend/build/web"
INTENT = {"domain_name": "reviewed.invalid", "operation": "register", "years": 2}


@contextmanager
def restricted_orders(restored):
    """Separate disposable runtime login, with append-only order/audit access."""
    secret = token_hex(32)
    role = "domain_fixture_operator"
    with restored.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{secret}'")
        db.exec_driver_sql("REVOKE CONNECT ON DATABASE domain_orders_source, domain_orders_auth FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE domain_orders_restore TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA domains TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA domains TO {role}")
        db.exec_driver_sql(f"GRANT INSERT ON domains.orders, domains.audit TO {role}")
        # The existing product account has only its ID column. PostgreSQL
        # requires a column UPDATE grant for the tenant FOR UPDATE lock;
        # receipt and audit comparison need no UPDATE grant on their tables.
        db.exec_driver_sql(f"GRANT UPDATE (tenant_id) ON domains.accounts TO {role}")
    actor = create_engine(restored.url.set(username=role, password=secret), hide_parameters=True)
    try:
        with actor.connect() as db:
            assert db.scalar(text("SELECT current_user")) == role
            assert db.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user")) is False
            for table in ("orders", "audit", "domains", "draft_records"):
                for operation in ("UPDATE", "DELETE", "TRUNCATE"):
                    assert db.scalar(text("SELECT has_table_privilege(current_user, :table, :operation)"),
                                     {"table": "domains." + table, "operation": operation}) is False
            for database in ("domain_orders_source", "domain_orders_auth"):
                assert db.scalar(text("SELECT has_database_privilege(current_user, :database, 'CONNECT')"),
                                 {"database": database}) is False
            assert db.scalar(text("SELECT has_schema_privilege(current_user, 'domains', 'CREATE')")) is False
        with actor.begin() as db:
            for statement in ("DELETE FROM domains.orders WHERE false",
                              "UPDATE domains.orders SET status=status WHERE false",
                              "UPDATE domains.audit SET action=action WHERE false",
                              "UPDATE domains.draft_records SET ttl=ttl WHERE false"):
                try:
                    with db.begin_nested():
                        db.exec_driver_sql(statement)
                except DBAPIError as exc:
                    assert exc.orig.sqlstate == "42501"
                else:
                    raise AssertionError("Unexpected write privilege on restored history")
        yield actor
    finally:
        actor.dispose()


@contextmanager
def fixture(source, restored, auth, pg, *, browser):
    tenant, other, owner, observer, foreign, reviewer = (uuid4() for _ in range(6))
    m.initialize(source)
    initialize_login(auth, PRODUCT)
    login = configured_fixture_login(PRODUCT, auth)
    identities = {
        "operator": (tenant, owner, ["dns.read", "dns.manage"]),
        "observer": (tenant, observer, ["dns.read", "dns.manage"]),
        "foreign": (other, foreign, ["dns.read", "dns.manage"]),
        "reader": (tenant, uuid4(), ["dns.read"]),
        "manager": (tenant, uuid4(), ["dns.manage"]),
    }
    passwords = {label: token_urlsafe(24) for label in identities}
    for label, (org, actor, permissions) in identities.items():
        login.provision(str(org), str(actor), label, permissions, password=passwords[label])

    with source.begin() as db:
        db.execute(m.Account.__table__.insert(), [{"tenant_id": org} for org in (tenant, other)])
    plans = {org: Package(org, True, 4, 8) for org in (tenant, other)}
    calls = []
    dns = {}
    dns_calls = []
    unavailable = Event()
    committed = []

    def plan(org):
        calls.append(org)
        if unavailable.is_set():
            raise OSError("Synthetic plan unavailable")
        return plans[org]

    def txt(name):
        dns_calls.append(name)
        return dns[name]

    def unrelated(*args, **kwargs):
        raise AssertionError("Unrelated provider invoked")

    def app(engine, *, lose=False, expired=False):
        instance = create_app(verify=login, service=Domains(
            sessionmaker(engine), plan, txt, "mail.example.invalid", certificate=unrelated,
        ))
        ProductLicenses(
            PRODUCT, {"fixture": {PRODUCT: ["orders"]}},
            [Subscription(str(org), "fixture", "active", 0, 2 if expired else int(time()) + 900)
             for org in (tenant, other)],
            required={"dns.read": "orders", "dns.manage": "orders"},
        ).install(instance)
        if lose:
            @instance.middleware("http")
            async def lose_response(request, call_next):
                response = await call_next(request)
                if request.method == "POST" and request.url.path == (
                    f"{ROOT}/tenants/{tenant}/order-requests"
                ) and response.status_code == 200:
                    committed.append(response.status_code)
                    unavailable.set()
                    return JSONResponse({"detail": "Synthetic unavailable reply"}, 503)
                return response
        return instance

    @contextmanager
    def acting(origin, label):
        org = identities[label][0]
        token = login.local(str(org), label, passwords[label])["token"]
        try:
            with Client(base_url=origin, trust_env=False, follow_redirects=False,
                        headers={"Authorization": "Bearer " + token}) as client:
                yield client
        finally:
            login.logout(token)
            assert login.resolve(token) is None

    scope = f"{ROOT}/tenants/{tenant}"
    foreign_scope = f"{ROOT}/tenants/{other}"
    path = scope + "/order-requests"
    receipt_path = path + "/receipt"

    with _loopback(app(source)) as origin:
        with acting(origin, "operator") as client:
            # Preserve unrelated verified draft and earlier closed same-name
            # order. Ownership is synthetic, using only the explicit txt map.
            claim = client.post(scope + "/claims", json={"name": "unchanged.invalid"})
            assert claim.status_code == 201
            claim = claim.json()
            dns[claim["verification_record_name"]] = [claim["verification_value"]]
            assert client.post(scope + "/claims/" + claim["id"] + "/verify").json() == {"verified": True}
            zone = client.put(scope + "/claims/" + claim["id"] + "/zone", json={
                "expected_revision": 0, "name": "www", "type": "A",
                "ttl": 300, "contents": ["192.0.2.8"],
            })
            assert zone.status_code == 200
            earlier = client.post(scope + "/orders", json=INTENT)
            assert earlier.status_code == 202
            earlier_id = UUID(earlier.json()["id"])
        with acting(origin, "foreign") as client:
            foreign_prior = client.post(foreign_scope + "/orders", json=INTENT)
            assert foreign_prior.status_code == 202
            foreign_id = UUID(foreign_prior.json()["id"])
    with sessionmaker(source).begin() as db:
        reconcile_order(db, tenant, SimpleNamespace(id=reviewer), RegistrarReceipt(
            tenant, earlier_id, INTENT["domain_name"], INTENT["operation"], INTENT["years"],
            "fixture", "closed-prior", "canceled",
        ))
    pg("pg_dump", "-Fc", "--schema=domains", "-f", "domain-orders.dump", "domain_orders_source")
    pg("pg_restore", "-e", "-1", "-d", "domain_orders_restore", "domain-orders.dump")
    original = snapshot(source)
    assert snapshot(restored) == original
    old_dns_calls = len(dns_calls)

    with restricted_orders(restored) as runtime:
        sample = {"order_id": str(uuid4()), **INTENT}
        # Actual explicit licence denies both routes even to an otherwise valid role.
        before_calls = len(calls)
        with _loopback(app(runtime, expired=True)) as origin:
            with acting(origin, "operator") as client:
                assert client.post(path, json=sample).status_code == 403
                assert client.get(receipt_path, params=sample).status_code == 403
        assert len(calls) == before_calls and snapshot(restored) == original

        instance = app(runtime, lose=True)
        if browser:
            verify_compiled_fonts(BUILD)
            instance.mount("/", StaticFiles(directory=BUILD, html=True))
        with _loopback(instance) as origin:
            for label in ("reader", "manager", "foreign"):
                with acting(origin, label) as client:
                    assert client.post(path, json=sample).status_code == 403
                    assert client.get(receipt_path, params=sample).status_code == 403
            unavailable.set()
            with acting(origin, "operator") as client:
                assert client.post(path, json=sample).status_code == 503
                assert client.get(receipt_path, params=sample).status_code == 404
            unavailable.clear()
            assert snapshot(restored) == original

            # Real late transaction failure after request row insertion.
            # The restored database deliberately retains an earlier create
            # event in the same tenant. Reject only the new fixture reference,
            # not that valid prior event, while validating existing rows.
            rejected_id = UUID(sample["order_id"])
            with restored.begin() as db:
                db.exec_driver_sql(
                    "ALTER TABLE domains.audit ADD CONSTRAINT fixture_reject_order "
                    f"CHECK (action <> 'domain.order.create' OR tenant_id <> '{tenant}'::uuid "
                    f"OR resource <> '{rejected_id}'::uuid)"
                )
            try:
                with acting(origin, "operator") as client:
                    assert client.post(path, json=sample).status_code == 409
                    assert client.get(receipt_path, params=sample).status_code == 404
                assert snapshot(restored) == original
            finally:
                with restored.begin() as db:
                    db.exec_driver_sql("ALTER TABLE domains.audit DROP CONSTRAINT fixture_reject_order")

            # Two real sessions submit the same reviewed ID, under account lock;
            # exact replay creates one row/audit, different ID for open order conflicts.
            raced = {"order_id": str(uuid4()), **INTENT, "domain_name": "contended.invalid"}
            gate = Barrier(2, timeout=10)
            foreign_path = foreign_scope + "/order-requests"

            def attempt():
                with acting(origin, "foreign") as client:
                    gate.wait()
                    response = client.post(foreign_path, json=raced)
                    assert response.status_code == 200
                    return response.json()

            with ThreadPoolExecutor(max_workers=2) as pool:
                first, second = pool.submit(attempt), pool.submit(attempt)
                assert first.result() == second.result()
            with acting(origin, "foreign") as client:
                assert client.post(foreign_path, json={**raced, "order_id": str(uuid4())}).status_code == 409
            with acting(origin, "operator") as client:
                # Global ID collision must not disclose or replace another tenant's order.
                assert client.post(path, json={**raced, "domain_name": "collision.invalid"}).status_code == 409
            baseline = snapshot(restored)
            assert order_delta(original, baseline, 1) == 1
            assert snapshot(source) == original

            def verify(review, receipt):
                assert committed == [200] and unavailable.is_set()
                assert receipt == {**review, "tenant_id": str(tenant), "status": "pending", "dispatch_attempted": False}
                saved = snapshot(restored)
                call_count = len(calls)
                with acting(origin, "operator") as client:
                    result = client.get(receipt_path, params=review)
                    assert result.status_code == 200 and result.json() == receipt
                    assert "no-store" in result.headers["cache-control"]
                    assert client.get(receipt_path, params={**review, "years": 3}).status_code == 409
                    assert client.get(receipt_path, params={**review, "order_id": str(uuid4())}).status_code == 404
                    # An earlier same-name terminal order must retain its own
                    # exact receipt, not be confused with the newest request.
                    prior = client.get(receipt_path, params={**review, "order_id": str(earlier_id)})
                    assert prior.status_code == 200
                    assert prior.json() == {**review, "order_id": str(earlier_id),
                                            "tenant_id": str(tenant), "status": "canceled",
                                            "dispatch_attempted": False}
                    history = client.get(scope + "/order-review", params={"name": review["domain_name"]}).json()
                    assert history["total"] == 2 and history["claim"] is None and history["draft"] is None
                    assert {(r["id"], r["status"]) for r in history["items"]} == {
                        (str(earlier_id), "canceled"), (review["order_id"], "pending")}
                with acting(origin, "observer") as client:
                    assert client.get(receipt_path, params=review).status_code == 404
                with acting(origin, "foreign") as client:
                    assert client.get(receipt_path, params=review).status_code == 403
                    assert client.get(foreign_path + "/receipt", params=review).status_code == 404
                    other_result = client.get(foreign_path + "/receipt", params={**review, "order_id": str(foreign_id)})
                    assert other_result.status_code == 200 and other_result.json()["tenant_id"] == str(other)
                with sessionmaker(restored)() as db:
                    row = db.get(m.DomainOrder, UUID(review["order_id"]))
                    assert (row.tenant_id, row.created_by_user_id, row.provider, row.provider_order_id) == (
                        tenant, owner, "manual", None)
                    audit = db.scalars(select(m.Audit).where(m.Audit.resource == row.id)).all()
                    assert len(audit) == 1 and audit[0].actor == owner and audit[0].tenant_id == tenant
                    assert audit[0].details == {"domain": review["domain_name"], "operation": "register", "years": 2}
                    assert audit[0].action == "domain.order.create"
                assert snapshot(source) == original and snapshot(restored) == saved
                assert order_delta(baseline, saved, 1) == 1
                assert order_delta(original, saved, 2) == 2
                assert len(calls) == call_count and len(dns_calls) == old_dns_calls

            yield origin, str(tenant), passwords["operator"], login, verify, acting


def exercise(page, origin, tenant, password, login, verify, acting):
    path = f"{ROOT}/tenants/{tenant}/order-requests"
    page.set_viewport_size({"width": 360, "height": 1900})
    fonts_loaded = track_compiled_fonts(page, origin)
    token = sign_in(page, origin, ROOT, tenant, password, login)
    fonts_loaded()
    button = lambda label: page.get_by_role("button", name=label, exact=True)
    fields = page.locator("flt-semantics input, flt-semantics textarea")
    # Four IPv4 draft inputs precede the new order editor; the workspace lookup
    # follows it. Verify actual field values and exact submitted payload below.
    button("Review new domain order").wait_for()
    enter_field(page, fields.nth(4), INTENT["domain_name"], obscured=False)
    fields.nth(5).click()
    replace_focused_field(page, "1", "2")
    button("Review new domain order").click()
    require_visible_review(page, button("Confirm local order request"), (
        "Check domain order details", "Review domain order: Registration · reviewed.invalid · 2 years",
    ))
    with reply(page, origin, path, "POST") as saved:
        button("Confirm local order request").click()
    assert saved.value.status == 503
    review = saved.value.request.post_data_json
    assert set(review) == {"order_id", *INTENT.keys()}
    assert {key: review[key] for key in INTENT} == INTENT
    assert UUID(review["order_id"]).version == 4

    def exact_receipt(r):
        uri = urlsplit(r.url)
        return (r.url.startswith(origin + "/") and uri.path == path + "/receipt"
                and r.request.method == "GET"
                and parse_qs(uri.query) == {k: [str(v)] for k, v in review.items()})

    button("Check exact order receipt").wait_for()
    assert not button("Confirm local order request").count()
    with page.expect_response(exact_receipt) as checked:
        button("Check exact order receipt").click()
    assert checked.value.status == 200
    receipt = checked.value.json()
    button("Clear order receipt").wait_for()
    require_visible_review(page, button("Clear order receipt"), (
        "Check domain order receipt", "Order receipt: Registration · reviewed.invalid · 2 years",
    ))
    sign_out(page, origin, ROOT, token, login)
    assert not button("Check exact order receipt").count()

    # A new sign-in/reload can recover the saved reference without a POST.
    token = sign_in(page, origin, ROOT, tenant, password, login)
    fonts_loaded()
    button("Recover a previous order").click()
    enter_field(page, fields.nth(4), INTENT["domain_name"], obscured=False)
    fields.nth(5).click()
    replace_focused_field(page, "1", "2")
    enter_field(page, fields.nth(6), review["order_id"], obscured=False)
    button("Review receipt lookup").click()
    require_visible_review(page, button("Check exact order receipt"), (
        "Check domain order details", "Review domain order: Registration · reviewed.invalid · 2 years",
    ))
    assert not button("Confirm local order request").count()
    with page.expect_response(exact_receipt) as found:
        button("Check exact order receipt").click()
    assert found.value.status == 200 and found.value.json() == receipt
    require_visible_review(page, button("Clear order receipt"), (
        "Check domain order receipt", "Order receipt: Registration · reviewed.invalid · 2 years",
    ))
    sign_out(page, origin, ROOT, token, login)
    fonts_loaded()
    verify(review, receipt)


def http_only(origin, tenant, password, login, verify, acting):
    path = f"{ROOT}/tenants/{tenant}/order-requests"
    review = {"order_id": str(uuid4()), **INTENT}
    with acting(origin, "operator") as client:
        assert client.post(path, json=review).status_code == 503
        checked = client.get(path + "/receipt", params=review)
        assert checked.status_code == 200
    verify(review, checked.json())


def run(browser=True):
    with disposable() as (fresh, pg):
        engines = [fresh("domain_orders_" + n) for n in ("source", "restore", "auth")]
        try:
            with fixture(*engines, pg, browser=browser) as args:
                if browser:
                    run_local(ROOT, args, exercise, [200, 503, 200, 200, 200])
                else:
                    http_only(*args)
        finally:
            for engine in engines:
                engine.dispose()
    print("Domains reviewed manual order, exact receipt after unavailable reply, restore and isolation passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--http-only", action="store_true")
    run(not parser.parse_args().http_only)
