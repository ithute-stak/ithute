"""Disabled webhook metadata acceptance on disposable restored PostgreSQL.

No webhook dispatch, network provider, raw signing material, real customer,
credential issuance or source-system access. All HTTP clients are loopback.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from secrets import token_hex, token_urlsafe
from threading import Barrier, Event
from time import time
from uuid import UUID, uuid4

from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from httpx import Client
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from ithute_developer import create_app, storage as m
from ithute_developer.service import Developer, Entitlement, Reference
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize
from ithute_shared.security import ProductSecurity, initialize as controls

from .fixture_login import configured_fixture_login, fixture_login
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot

PRODUCT = "developer"
ROOT = "/api/v1/" + PRODUCT
BUILD = Path(__file__).resolve().parents[2] / "products/developer/frontend/build/web"
HOOKS, AUDIT = ("developer", "webhooks"), ("developer", "audit")
EVENT = "mail.received"
TARGET = "https://hooks.example.invalid/events"


def endpoint(tenant):
    return f"{ROOT}/tenants/{tenant}/webhooks/staged-registrations"


def accepted(result, status=200):
    assert result.status_code == status, (result.request.method, result.request.url.path,
                                          result.status_code)
    if status == 200:
        assert "no-store" in result.headers["cache-control"]
    return result.json()


def delta(before, after, intent, actor):
    """Independently reconcile every table, one disabled row and one audit."""
    assert before.keys() == after.keys()
    for table in before.keys() - {HOOKS, AUDIT}:
        assert before[table] == after[table], table
    for table in (HOOKS, AUDIT):
        assert len(after[table]) == len(before[table]) + 1
        assert set(before[table]) <= set(after[table])
    (row,) = (json.loads(s) for s in set(after[HOOKS]) - set(before[HOOKS]))
    (entry,) = (json.loads(s) for s in set(after[AUDIT]) - set(before[AUDIT]))
    receipt = {**intent, "active": False, "delivery_enabled": False}
    expected = {k: v for k, v in receipt.items() if k != "delivery_enabled"}
    expected["id"] = expected.pop("request_id")
    expected["product"] = expected.pop("requested_product")
    assert set(row) == set(expected) | {"created_at"}
    assert row["active"] is False
    assert {k: row[k] for k in expected} == expected
    digest = sha256(json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert (entry["tenant_id"], entry["actor_user_id"], entry["resource_type"],
            entry["resource_id"], entry["action"]) == (
        row["tenant_id"], str(actor), "webhooks", row["id"], "webhook.stage.v1." + digest)
    return receipt


@contextmanager
def restricted(restored):
    assert restored.url.host == "127.0.0.1" and restored.url.database == "developer_hook_restore"
    role, secret = "developer_hook_fixture", token_hex(32)
    denied = ("developer_hook_source", "developer_hook_auth", "developer_hook_cross",
              "developer_hook_partial")
    with restored.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{secret}'")
        db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {', '.join(denied)} FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE developer_hook_restore TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA developer TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA developer TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (tenant_id) ON developer.accounts TO {role}")
        db.exec_driver_sql(f"GRANT INSERT ON developer.webhooks, developer.audit TO {role}")
    runtime = create_engine(restored.url.set(username=role, password=secret), hide_parameters=True)
    try:
        with runtime.connect() as db:
            assert db.scalar(text("SELECT current_user")) == role
            assert not db.scalar(text("SELECT rolsuper OR rolcreaterole OR rolcreatedb FROM pg_roles WHERE rolname=current_user"))
            assert not db.scalar(text("SELECT has_schema_privilege(current_user,'developer','CREATE')"))
            for database in denied:
                assert not db.scalar(text("SELECT has_database_privilege(current_user,:d,'CONNECT')"), {"d": database})
            for table in ("access_requests", "audit", "clients", "api_keys", "webhooks"):
                for op in ("UPDATE", "DELETE", "TRUNCATE"):
                    assert not db.scalar(text("SELECT has_table_privilege(current_user,:t,:p)"), {"t": "developer." + table, "p": op})
                assert db.scalar(text("SELECT has_table_privilege(current_user,:t,'INSERT')"),
                                 {"t": "developer." + table}) == (table in ("webhooks", "audit"))
        yield runtime
    finally:
        runtime.dispose()


def exercise_browser(origin, tenant, password, login, fixed):
    from .browser_controls import (
        enter_field, reply, require_visible_reference, require_visible_review,
        run_local, sign_in, sign_out, track_compiled_fonts, verify_compiled_fonts,
    )
    receipt = None
    path = endpoint(tenant)

    def exercise(page, _origin):
        nonlocal receipt
        page.set_viewport_size({"width": 360, "height": 1500})
        fonts = track_compiled_fonts(page, origin)
        token = sign_in(page, origin, ROOT, str(tenant), password, login, username="operator")
        button = lambda label: page.get_by_role("button", name=label, exact=True)

        def field(label, value):
            control = page.locator(
                f'flt-semantics input[aria-label^="{label}"], flt-semantics textarea[aria-label^="{label}"]')
            control.wait_for(state="visible")
            control.scroll_into_view_if_needed()
            enter_field(page, control, value, obscured=False)

        field("Active client record ID", fixed["client"])
        review_path = f"{ROOT}/tenants/{tenant}/webhooks/review-client?client_id={fixed['client']}"
        with reply(page, origin, review_path, "GET") as checked:
            button("Check authorized webhook events").click()
        expected_binding = {k: fixed[k] for k in ("client", "tenant_id", "owner_user_id", "requested_product")}
        assert checked.value.status == 200 and checked.value.json() == {**expected_binding, "events": [EVENT]}
        page.get_by_role("checkbox", name=EVENT, exact=True).click()
        field("Exact HTTPS endpoint path", fixed["target"])
        field("Opaque signing reference ID", fixed["reference_id"])
        button("Review disabled webhook").click()
        confirm = button("Confirm disabled webhook staging")
        key = require_visible_reference(page, confirm, "Review reference · ")
        assert str(UUID(key)) == key and UUID(key).version == 4
        intent = {**fixed, "request_id": key}
        labels = ["Event · " + EVENT, "Endpoint · " + fixed["target"],
                  "Client · " + fixed["client"], "Product · " + fixed["requested_product"],
                  "Owner · " + fixed["owner_user_id"], "Organisation · " + fixed["tenant_id"],
                  "Opaque reference · " + fixed["reference_id"], "Review reference · " + key,
                  "Disabled · no webhook delivery or credential issuance"]
        require_visible_review(page, confirm, ["Review disabled webhook details", *labels])
        with reply(page, origin, path, "POST") as saved:
            confirm.press("Enter")
        assert saved.value.status == 503 and saved.value.request.post_data_json == intent
        confirm.wait_for(state="detached")
        check = button("Check stored webhook receipt")
        require_visible_review(page, check, ["Outcome unconfirmed. Keep the original reference and check its stored receipt."])
        query = "?request_id=" + key
        with reply(page, origin, path + "/receipt" + query, "GET") as read:
            check.click()
        assert read.value.status == 200 and "no-store" in read.value.headers["cache-control"]
        receipt = read.value.json()
        assert receipt["active"] is False and receipt["delivery_enabled"] is False
        assert receipt == {**intent, "active": False, "delivery_enabled": False}
        visible = ["Stored disabled webhook receipt", *labels]
        require_visible_review(page, button("Clear webhook receipt"), visible)
        assert not confirm.count()
        sign_out(page, origin, ROOT, token, login)
        token = sign_in(page, origin, ROOT, str(tenant), password, login, username="operator")
        field("Original webhook review reference", key)
        with reply(page, origin, path + "/receipt" + query, "GET") as again:
            button("Find stored webhook receipt").click()
        assert again.value.status == 200 and again.value.json() == receipt
        require_visible_review(page, button("Clear webhook receipt"), visible)
        assert not confirm.count()
        sign_out(page, origin, ROOT, token, login)
        fonts()

    verify_compiled_fonts(BUILD)
    run_local(ROOT, (origin,), exercise, [200, 503, 200, 200, 200])
    assert receipt is not None
    return receipt


def run(secured=False, browser=False):
    assert not (secured and browser)
    with disposable() as (fresh, pg):
        engines = [fresh("developer_hook_" + part) for part in ("source", "restore", "auth", "cross", "partial")]
        source, restored, auth, cross, partial = engines
        try:
            m.initialize(source)
            initialize(auth, PRODUCT)
            initialize(cross, "hardware")
            tenant, foreign = uuid4(), uuid4()
            tenants = (tenant, foreign)
            with sessionmaker(source).begin() as db:
                db.add_all(m.Account(tenant_id=t) for t in tenants)
            security, seed = None, None
            if secured:
                import pyotp
                controls(auth, PRODUCT)
                seed = pyotp.random_base32()
                security = ProductSecurity(PRODUCT, auth, secret=lambda *_: seed)
            login = configured_fixture_login(PRODUCT, auth, security=security)
            cross_login = ProductLogin("hardware", cross)
            cross_password = token_urlsafe(24)
            cross_login.provision(str(tenant), str(uuid4()), "cross", ["hardware.read"], password=cross_password)
            wrong = {"Authorization": "Bearer " + cross_login.local(str(tenant), "cross", cross_password)["token"]}
            actors = {}
            elevated = ["developer.read", "platform.owner", "developer.step_up"]
            hook = [*elevated, "developer.webhooks"]
            applicant = ["developer.read", "developer.request"]
            for name, org, permissions in (
                ("operator", tenant, hook), ("observer", tenant, hook),
                ("owner", tenant, [*hook, "developer.request"]), ("reader", tenant, ["developer.read"]),
                ("low", tenant, ["developer.read", "developer.webhooks"]),
                ("write_only", tenant, ["developer.webhooks", "platform.owner", "developer.step_up"]),
                ("reviewer", tenant, [*elevated, "developer.review", "developer.clients"]),
                ("applicant", tenant, applicant),
                ("foreign", foreign, [*hook, "developer.review", "developer.clients"]),
                ("foreignapplicant", foreign, applicant),
            ):
                actor, password = uuid4(), token_urlsafe(24)
                login.provision(str(org), str(actor), name, permissions, password=password)
                if security:
                    security.enroll(str(org), str(actor), "fixture")
                actors[name] = (org, actor, password)
            grants = {(org, actor, "email"): Entitlement(org, actor, "email", True, True,
                      frozenset({"events:" + EVENT, "mail.read"}), 1)
                      for name, (org, actor, _) in actors.items()
                      if name in ("applicant", "owner", "foreignapplicant")}
            references = {key: Reference(*key, uuid4()) for key in grants}
            blocked, ref_blocked = Event(), Event()
            calls = []
            commits = []

            def policy(org, actor, product):
                calls.append("entitlement")
                if blocked.is_set():
                    raise OSError("Synthetic unavailable policy")
                return grants.get((org, actor, product))

            def reference(org, actor, product, key):
                calls.append("reference")
                if ref_blocked.is_set():
                    raise OSError("Synthetic unavailable reference")
                expected = references.get((org, actor, product))
                return expected if expected and expected.id == key else None

            path = endpoint(tenant)
            foreign_path = endpoint(foreign)

            def app(engine, *, expired=False, lose=False, compiled=False):
                instance = create_app(verify=login, service=Developer(sessionmaker(engine), policy, reference))
                ProductLicenses(PRODUCT, {"fixture": {PRODUCT: ["read", "request", "review", "clients", "webhooks"]}},
                    [Subscription(str(org), "fixture", "canceled" if expired else "active",
                                  0, int(time()) + 1800) for org in tenants],
                    required={"developer.read": "read", "developer.request": "request",
                         "developer.review": "review", "developer.clients": "clients",
                         "developer.webhooks": "webhooks"}).install(instance)

                if lose:
                    @instance.middleware("http")
                    async def lost_reply(request, call_next):
                        result = await call_next(request)
                        if request.method == "POST" and request.url.path == path and result.status_code == 200:
                            commits.append(200)
                            blocked.set()
                            ref_blocked.set()
                            return JSONResponse({"detail": "Synthetic unavailable reply"}, status_code=503,
                                                headers={"Cache-Control": "private, no-store"})
                        return result
                if compiled:
                    instance.mount("/", StaticFiles(directory=BUILD, html=True), name="web")
                return instance

            def client(origin, token=None):
                return Client(base_url=origin, trust_env=False, follow_redirects=False,
                              headers={"Authorization": "Bearer " + token} if token else {})

            tokens = {}

            @contextmanager
            def acting(origin, name):
                # Factor replay is checked on the actual login route for each
                # independent actor. Retain that one local session in this run.
                if name not in tokens:
                    org, actor, password = actors[name]
                    with client(origin) as unauthenticated:
                        result = fixture_login(unauthenticated, ROOT + "/auth/login",
                            dict(tenant=str(org), username=name, password=password), seed=seed)
                    tokens[name] = result.json()["token"]
                    grant = login.resolve(tokens[name])
                    assert (grant.tenant, grant.subject) == (str(org), str(actor))
                with client(origin, tokens[name]) as active:
                    yield active

            def provision(origin, name, reviewer):
                org, owner, _ = actors[name]
                base = f"{ROOT}/tenants/{org}"
                with acting(origin, name) as active:
                    application = accepted(active.post(base + "/requests", json={
                        "product": "email", "justification": "Synthetic disabled webhook review"}), 201)["id"]
                with acting(origin, reviewer) as active:
                    accepted(active.post(base + f"/requests/{application}/decision", json={"decision": "approved"}))
                    record = accepted(active.post(base + "/clients", json={
                        "owner_user_id": str(owner), "product": "email",
                        "client_id": "fixture." + name, "name": "Synthetic client",
                        "scopes": ["events:" + EVENT, "mail.read"]}), 201)["id"]
                return dict(client=record, tenant_id=str(org), owner_user_id=str(owner),
                            requested_product="email", event=EVENT, target=TARGET,
                            reference_id=str(references[(org, owner, "email")].id))

            def lookup(active, base, intent, status=200):
                return accepted(active.get(base + "/receipt", params={"request_id": intent["request_id"]}), status)

            with _loopback(app(source)) as origin:
                fixed = provision(origin, "applicant", "reviewer")
                self_fixed = provision(origin, "owner", "reviewer")
                foreign_fixed = provision(origin, "foreignapplicant", "foreign")
                historical = {**fixed, "target": TARGET + "/history", "request_id": str(uuid4())}
                foreign_intent = {**foreign_fixed, "request_id": str(uuid4())}
                with acting(origin, "operator") as operator:
                    before = snapshot(source)
                    old_receipt = accepted(operator.post(path, json=historical))
                    assert old_receipt == delta(before, snapshot(source), historical, actors["operator"][1])
                with acting(origin, "foreign") as operator:
                    before = snapshot(source)
                    foreign_receipt = accepted(operator.post(foreign_path, json=foreign_intent))
                    assert foreign_receipt == delta(before, snapshot(source), foreign_intent, actors["foreign"][1])

            original = snapshot(source)
            pg("pg_dump", "-Fc", "--schema=developer", "-f", "webhook.dump", "developer_hook_source")
            pg("pg_restore", "-e", "-1", "-d", "developer_hook_restore", "webhook.dump")
            assert snapshot(restored) == original
            pg("pg_dump", "-Fc", "--schema=developer", "--exclude-table-data=developer.audit",
               "-f", "webhook-partial.dump", "developer_hook_source")
            pg("pg_restore", "-e", "-1", "-d", "developer_hook_partial", "webhook-partial.dump")
            incomplete = snapshot(partial)
            assert incomplete == {table: ([] if table == AUDIT else rows) for table, rows in original.items()}
            with _loopback(app(partial)) as origin, acting(origin, "operator") as operator:
                # With no provenance receipt is not disclosed; never overwrite.
                lookup(operator, path, historical, 404)
                assert operator.post(path, json=historical).status_code == 409
            assert snapshot(partial) == incomplete

            with restricted(restored) as runtime:
                intent = {**fixed, "request_id": str(uuid4())}
                with _loopback(app(runtime, expired=True)) as origin, acting(origin, "operator") as operator:
                    assert operator.post(path, json=intent).status_code == 403
                    lookup(operator, path, historical, 403)
                with _loopback(app(runtime)) as origin:
                    with client(origin) as anon:
                        assert anon.post(path, json=intent).status_code == 401
                        assert anon.get(path + "/receipt", params={"request_id": historical["request_id"]}).status_code == 401
                        assert anon.post(path, json=intent, headers=wrong).status_code == 401
                    for name in ("reader", "low", "reviewer", "write_only", "applicant", "foreign"):
                        with acting(origin, name) as operator:
                            assert operator.post(path, json=intent).status_code == 403
                            lookup(operator, path, historical, 403)
                    with acting(origin, "owner") as operator:
                        assert operator.post(path, json={**self_fixed, "request_id": str(uuid4())}).status_code == 403
                    with acting(origin, "observer") as operator:
                        lookup(operator, path, historical, 404)
                        assert operator.post(path, json=historical).status_code == 409
                    with acting(origin, "operator") as operator:
                        lookup(operator, path, intent, 404)
                        assert lookup(operator, path, historical) == old_receipt
                        assert operator.post(path, json={**intent, "owner_user_id": str(uuid4())}).status_code == 409
                        assert operator.post(path, json={**intent, "reference_id": str(uuid4())}).status_code == 404
                        assert operator.post(path, json={**intent, "event": "mail.sent"}).status_code == 403
                        assert operator.post(path, json={**intent, "target": TARGET + "?fixture=not-allowed"}).status_code == 422
                        blocked.set()
                        assert operator.post(path, json=intent).status_code == 503
                        blocked.clear()
                        ref_blocked.set()
                        assert operator.post(path, json=intent).status_code == 503
                        ref_blocked.clear()
                    assert snapshot(restored) == original
                    with restored.begin() as db:
                        db.exec_driver_sql("ALTER TABLE developer.audit ADD CONSTRAINT fixture_reject_hook "
                                           "CHECK (left(action, length('webhook.stage.v1.')) <> 'webhook.stage.v1.'"
                                           f" OR resource_id <> '{intent['request_id']}')")
                    try:
                        with acting(origin, "operator") as operator:
                            assert operator.post(path, json=intent).status_code == 409
                            lookup(operator, path, intent, 404)
                        assert snapshot(restored) == original
                    finally:
                        with restored.begin() as db:
                            db.exec_driver_sql("ALTER TABLE developer.audit DROP CONSTRAINT fixture_reject_hook")
                    raced = {**intent, "target": TARGET + "/race"}
                    ready = Barrier(2, timeout=15)

                    def attempt():
                        with acting(origin, "operator") as operator:
                            ready.wait()
                            return accepted(operator.post(path, json=raced))

                    with ThreadPoolExecutor(max_workers=2) as pool:
                        first, second = pool.submit(attempt), pool.submit(attempt)
                        race_receipt = first.result()
                        assert race_receipt == second.result()
                    baseline = snapshot(restored)
                    assert race_receipt == delta(original, baseline, raced, actors["operator"][1])
                    with acting(origin, "operator") as operator:
                        assert operator.post(path, json={**raced, "request_id": str(uuid4())}).status_code == 409
                        assert operator.post(path, json={**raced, "target": TARGET + "/changed"}).status_code == 409
                    assert snapshot(restored) == baseline

                with _loopback(app(runtime, lose=True, compiled=browser)) as origin:
                    if browser:
                        receipt = exercise_browser(origin, tenant, actors["operator"][2], login, fixed)
                    else:
                        intent = {**fixed, "request_id": str(uuid4())}
                        with acting(origin, "operator") as operator:
                            assert operator.post(path, json=intent).status_code == 503
                            receipt = lookup(operator, path, intent)
                    saved = snapshot(restored)
                    assert receipt["active"] is False and receipt["delivery_enabled"] is False
                    assert receipt == delta(baseline, saved,
                        {k: v for k, v in receipt.items() if k not in ("active", "delivery_enabled")},
                        actors["operator"][1])
                    assert commits == [200] and blocked.is_set() and ref_blocked.is_set()
                    calls_before = len(calls)
                    with acting(origin, "operator") as operator:
                        assert lookup(operator, path, receipt) == receipt
                        assert lookup(operator, path, historical) == old_receipt
                        assert lookup(operator, path, raced) == race_receipt
                    with acting(origin, "observer") as operator:
                        lookup(operator, path, receipt, 404)
                    with acting(origin, "foreign") as operator:
                        lookup(operator, path, receipt, 403)
                        lookup(operator, foreign_path, receipt, 404)
                        assert lookup(operator, foreign_path, foreign_intent) == foreign_receipt
                    assert len(calls) == calls_before and snapshot(restored) == saved
                    assert snapshot(source) == original and snapshot(partial) == incomplete

                # Separate ordinary runtime during adapter outage: exact API
                # replay is a historical read, never a new commit. The compiled
                # UI above makes no second POST, verified by run_local.
                with _loopback(app(runtime)) as origin:
                    with acting(origin, "operator") as operator:
                        replay = {k: v for k, v in receipt.items()
                                  if k not in ("active", "delivery_enabled")}
                        assert accepted(operator.post(path, json=replay)) == receipt
                        assert operator.post(path, json={**replay, "target": TARGET + "/different"}).status_code == 409
                    assert len(calls) == calls_before and snapshot(restored) == saved
                    # Real sign-out makes every local fixture session unusable.
                    for token in tokens.values():
                        with client(origin, token) as active:
                            assert active.post(ROOT + "/auth/logout").status_code == 200
                            assert login.resolve(token) is None
                            assert active.get(path + "/receipt", params={"request_id": receipt["request_id"]}).status_code == 401
        finally:
            for engine in engines:
                engine.dispose()
    print("Developer disabled webhook metadata, exact recovered receipts and append-only PostgreSQL restore passed",
          "with Security" if secured else "without Security", "compiled browser" if browser else "HTTP")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", action="store_true")
    args = parser.parse_args()
    if args.browser:
        run(browser=True)
    else:
        run()
        run(secured=True)
