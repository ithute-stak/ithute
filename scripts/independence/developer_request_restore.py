"""Reviewed developer applications on disposable restored PostgreSQL only.

All product entitlements, credentials and records are synthetic. No routes
request client activation, key issuance, webhooks or any external action.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from pathlib import Path
from secrets import token_hex, token_urlsafe
from threading import Barrier, Event
from time import time
from uuid import uuid4

from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from ithute_developer import create_app, storage as m
from ithute_developer.request_contract import request_action
from ithute_developer.service import Developer, Entitlement
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize
from ithute_shared.security import ProductSecurity, initialize as controls
from .fixture_login import configured_fixture_login, fixture_login
from .rehearse import disposable, snapshot
from .measure_tenant_sessions import _loopback

PRODUCT = "developer"
ROOT = "/api/v1/" + PRODUCT
BUILD = Path(__file__).resolve().parents[2] / "products/developer/frontend/build/web"
FIELDS = {"product": "email", "justification": "Synthetic standalone application"}
REQUESTS, AUDIT = ("developer", "access_requests"), ("developer", "audit")


def scope(tenant):
    return f"{ROOT}/tenants/{tenant}/reviewed-requests"


def payload(product="email"):
    return {**FIELDS, "product": product, "request_id": str(uuid4())}


def accepted(response, status=200):
    assert response.status_code == status, (response.request.method, response.request.url.path, response.status_code)
    if status == 200:
        assert "no-store" in response.headers["cache-control"]
    return response.json()


def read(client, path, headers, reference):
    return client.get(path + "/receipt", headers=headers, params={"request_id": reference})


def delta(before, after, receipt):
    assert before.keys() == after.keys()
    for table in before.keys() - {REQUESTS, AUDIT}:
        assert before[table] == after[table], table
    assert len(after[REQUESTS]) == len(before[REQUESTS]) + 1
    assert set(before[REQUESTS]).issubset(after[REQUESTS])
    (row,) = (json.loads(s) for s in set(after[REQUESTS]) - set(before[REQUESTS]))
    assert (row["id"], row["tenant_id"], row["owner_user_id"], row["product"], row["justification"],
            row["status"], row["reviewer"], row["decided_at"]) == (
        receipt["request_id"], receipt["tenant_id"], receipt["owner_user_id"], receipt["product"],
        receipt["justification"], "pending", None, None)
    assert len(after[AUDIT]) == len(before[AUDIT]) + 2
    assert set(before[AUDIT]).issubset(after[AUDIT])
    events = [json.loads(s) for s in set(after[AUDIT]) - set(before[AUDIT])]
    binding = {k: v for k, v in receipt.items() if k not in {"version", "audit_id"}}
    assert {e["action"] for e in events} == {"access.request", request_action(binding)}
    for event in events:
        assert (event["tenant_id"], event["actor_user_id"], event["resource_type"], event["resource_id"]) == (
            row["tenant_id"], row["owner_user_id"], "access_requests", row["id"])
        if event["action"] != "access.request":
            assert event["id"] == receipt["audit_id"]
    assert receipt["version"] == 1 and receipt["credential_issued"] is False


@contextmanager
def restricted(restored):
    role, secret = "developer_request_fixture", token_hex(32)
    assert restored.url.host == "127.0.0.1" and restored.url.database == "developer_request_restore"
    denied = ("developer_request_source", "developer_request_auth", "developer_request_cross", "developer_request_partial")
    with restored.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{secret}'")
        db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {', '.join(denied)} FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE developer_request_restore TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA developer TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA developer TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (tenant_id) ON developer.accounts TO {role}")
        db.exec_driver_sql(f"GRANT INSERT ON developer.access_requests, developer.audit TO {role}")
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
                if table not in ("access_requests", "audit"):
                    assert not db.scalar(text("SELECT has_table_privilege(current_user,:t,'INSERT')"), {"t": "developer." + table})
        yield runtime
    finally:
        runtime.dispose()


def run(secured, *, browser=False, client_factory=TestClient):
    assert not (secured and browser)
    with disposable() as (fresh, pg):
        engines = [fresh("developer_request_" + part) for part in ("source", "restore", "auth", "cross", "partial")]
        source, restored, auth, cross, partial = engines
        try:
            m.initialize(source)
            initialize(auth, PRODUCT)
            initialize(cross, "hardware")
            tenant, foreign = uuid4(), uuid4()
            tenants = (tenant, foreign)
            with sessionmaker(source).begin() as db:
                db.add_all(m.Account(tenant_id=t) for t in tenants)
            seed, security = None, None
            if secured:
                import pyotp
                controls(auth, PRODUCT)
                seed = pyotp.random_base32()
                security = ProductSecurity(PRODUCT, auth, secret=lambda *_: seed)
            login = configured_fixture_login(PRODUCT, auth, security=security)
            other_login = ProductLogin("hardware", cross)
            actors = {}
            rights = ["developer.read", "developer.request"]
            for name, org, permissions in (
                ("requester", tenant, rights),
                ("history", tenant, rights),
                ("peer", tenant, rights),
                ("reviewer", tenant, ["developer.read", "developer.review", "platform.owner", "developer.step_up", "developer.clients"]),
                ("reader", tenant, ["developer.read"]),
                ("write_only", tenant, ["developer.request"]),
                ("foreign", foreign, rights),
            ):
                actor, password = uuid4(), token_urlsafe(24)
                login.provision(str(org), str(actor), name, permissions, password=password)
                if secured:
                    security.enroll(str(org), str(actor), "fixture")
                actors[name] = (org, actor, password)
            wrong_password = token_urlsafe(24)
            other_login.provision(str(tenant), str(uuid4()), "cross", ["hardware.read"], password=wrong_password)
            wrong_token = other_login.local(str(tenant), "cross", wrong_password)["token"]
            wrong_header = {"Authorization": "Bearer " + wrong_token}

            calls = []
            unavailable = Event()
            grants = {(org, actor, product): Entitlement(org, actor, product, True, True,
                      frozenset({product + ".read"}), 1)
                      for name, (org, actor, _) in actors.items()
                      if name in ("requester", "history", "peer", "foreign")
                      for product in ("email", "billing")}

            def policy(org, actor, product):
                calls.append((org, actor, product))
                if unavailable.is_set():
                    raise OSError("Synthetic entitlement unavailable")
                return grants.get((org, actor, product))

            def disconnected(*_):
                raise AssertionError("Unrelated provider called")

            def app(engine, *, licensed=True, compiled=False):
                instance = create_app(verify=login, service=Developer(sessionmaker(engine), policy, disconnected))
                ProductLicenses(PRODUCT, {"fixture": {PRODUCT: ["read", "request", "review", "clients"]}},
                    [Subscription(str(org), "fixture", "active" if licensed else "canceled", 0, int(time())+1800)
                     for org in tenants], required={"developer.read": "read", "developer.request": "request",
                          "developer.review": "review", "developer.clients": "clients"}).install(instance)

                @instance.middleware("http")
                async def unavailable_reply(request, call_next):
                    response = await call_next(request)
                    if request.method == "POST" and request.url.path == scope(tenant) and response.status_code == 200 and (
                        compiled or request.headers.get("x-fixture-lost") == "yes"
                    ):
                        unavailable.set()
                        return JSONResponse({"detail": "Synthetic unavailable reply"}, status_code=503,
                                            headers={"Cache-Control": "private, no-store"})
                    return response

                if compiled:
                    instance.mount("/", StaticFiles(directory=BUILD, html=True), name="web")
                return instance

            def signin(client, name):
                org, actor, password = actors[name]
                result = fixture_login(client, ROOT + "/auth/login",
                    dict(tenant=str(org), username=name, password=password), seed=seed)
                token = result.json()["token"]
                current = login.resolve(token)
                assert (current.tenant, current.subject) == (str(org), str(actor))
                return {"Authorization": "Bearer " + token}

            path = scope(tenant)
            with client_factory(app(source)) as client:
                history = signin(client, "history")
                reviewer = signin(client, "reviewer")
                foreign_h = signin(client, "foreign")
                old = payload()
                old_receipt = accepted(client.post(path, headers=history, json=old))
                foreign_intent = payload()
                foreign_receipt = accepted(client.post(scope(foreign), headers=foreign_h, json=foreign_intent))
                # Existing independent approval and client preview remain compatible.
                original = f"{ROOT}/tenants/{tenant}"
                assert client.post(original + f"/requests/{old['request_id']}/decision",
                    headers=reviewer, json={"decision": "approved"}).status_code == 200
                assert client.get(original + "/clients/approval", headers=reviewer,
                    params={"request_id": old["request_id"]}).status_code == 200
                assert accepted(read(client, path, history, old["request_id"])) == old_receipt
            baseline = snapshot(source)
            pg("pg_dump", "-Fc", "--schema=developer", "-f", "reviewed-request.dump", "developer_request_source")
            pg("pg_restore", "-e", "-1", "-d", "developer_request_restore", "reviewed-request.dump")
            assert snapshot(restored) == baseline
            pg("pg_dump", "-Fc", "--schema=developer", "--exclude-table-data=developer.audit",
               "-f", "reviewed-request-partial.dump", "developer_request_source")
            pg("pg_restore", "-e", "-1", "-d", "developer_request_partial", "reviewed-request-partial.dump")
            incomplete = snapshot(partial)
            assert incomplete.keys() == baseline.keys()
            for table in baseline:
                assert incomplete[table] == ([] if table == AUDIT else baseline[table])
            with client_factory(app(partial)) as client:
                assert read(client, path, history, old["request_id"]).status_code == 409
                assert client.post(path, headers=history, json=old).status_code == 409
            assert snapshot(partial) == incomplete

            with restricted(restored) as runtime:
                if browser:
                    from .developer_request_browser import exercise_browser
                    calls_before = len(calls)
                    with _loopback(app(runtime, compiled=True)) as origin:
                        receipt = exercise_browser(origin, tenant, actors["requester"][2], login)
                    delta(baseline, snapshot(restored), receipt)
                    assert len(calls) == calls_before + 1 and unavailable.is_set()
                    with client_factory(app(runtime)) as cleanup:
                        for headers in (history, reviewer, foreign_h):
                            assert cleanup.post(ROOT + "/auth/logout", headers=headers).status_code == 200
                else:
                    with client_factory(app(runtime)) as client:
                        requester = signin(client, "requester")
                        peer = signin(client, "peer")
                        reader = signin(client, "reader")
                        write_only = signin(client, "write_only")
                        assert accepted(read(client, path, history, old["request_id"])) == old_receipt
                        assert accepted(read(client, scope(foreign), foreign_h, foreign_intent["request_id"])) == foreign_receipt
                        assert read(client, path, requester, old["request_id"]).status_code == 404
                        assert read(client, path, foreign_h, old["request_id"]).status_code == 403
                        assert read(client, path, wrong_header, old["request_id"]).status_code == 401
                        for denied_h in (reader, write_only):
                            assert client.post(path, headers=denied_h, json=payload()).status_code == 403
                            assert read(client, path, denied_h, old["request_id"]).status_code == 403
                        with client_factory(app(runtime, licensed=False)) as denied:
                            assert denied.post(path, headers=requester, json=payload()).status_code == 403
                            assert read(denied, path, history, old["request_id"]).status_code == 403
                        assert snapshot(restored) == baseline
                        failed = payload()
                        with restored.begin() as db:
                            db.exec_driver_sql(f"ALTER TABLE developer.audit ADD CONSTRAINT fixture_reviewed_request_failure CHECK (resource_id <> '{failed['request_id']}') NOT VALID")
                        assert client.post(path, headers=requester, json=failed).status_code == 409
                        assert snapshot(restored) == baseline
                        assert read(client, path, requester, failed["request_id"]).status_code == 404
                        with restored.begin() as db:
                            db.exec_driver_sql("ALTER TABLE developer.audit DROP CONSTRAINT fixture_reviewed_request_failure")
                        same = payload()
                        barrier = Barrier(2)
                        def submit(_):
                            with client_factory(app(runtime)) as competing:
                                barrier.wait(timeout=10)
                                return accepted(competing.post(path, headers=requester, json=same))
                        with ThreadPoolExecutor(max_workers=2) as pool:
                            first, second = list(pool.map(submit, range(2)))
                        assert first == second
                        delta(baseline, snapshot(restored), first)
                        before_lost = snapshot(restored)
                        # Both different owners have an eligible unused billing
                        # product. A global UUID collision must not overwrite or
                        # expose the first request, even in the same tenant.
                        conflict = dict(same, product="billing")
                        assert client.post(path, headers=peer, json=conflict).status_code == 409
                        assert client.post(scope(foreign), headers=foreign_h, json=conflict).status_code == 409
                        assert read(client, path, peer, same["request_id"]).status_code == 404
                        assert read(client, scope(foreign), foreign_h, same["request_id"]).status_code == 404
                        assert snapshot(restored) == before_lost
                        uncertain = payload("billing")
                        assert client.post(path, headers={**requester, "x-fixture-lost": "yes"}, json=uncertain).status_code == 503
                        called = len(calls)
                        receipt = accepted(read(client, path, requester, uncertain["request_id"]))
                        delta(before_lost, snapshot(restored), receipt)
                        stable = snapshot(restored)
                        assert accepted(client.post(path, headers=requester, json=uncertain)) == receipt
                        assert accepted(read(client, path, history, old["request_id"])) == old_receipt
                        assert accepted(client.post(path, headers=history, json=old)) == old_receipt
                        assert client.post(path, headers=requester,
                            json={**uncertain, "justification": "Different synthetic reason"}).status_code == 409
                        assert read(client, path, peer, uncertain["request_id"]).status_code == 404
                        assert read(client, scope(foreign), foreign_h, uncertain["request_id"]).status_code == 404
                        assert len(calls) == called and snapshot(restored) == stable
                        assert client.post(path, headers=peer, json=payload()).status_code == 503
                        assert snapshot(restored) == stable
                        for headers in (history, reviewer, foreign_h, requester, peer, reader, write_only):
                            assert client.post(ROOT + "/auth/logout", headers=headers).status_code == 200
                        assert read(client, path, requester, uncertain["request_id"]).status_code == 401
                assert snapshot(source) == baseline
                assert snapshot(partial) == incomplete
            other_login.logout(wrong_token)
            assert other_login.resolve(wrong_token) is None
            print(f"Developer reviewed request restricted restore passed: Security={secured}; browser={browser}; "
                  "exact application receipt, independent historical approval, full store, no credential/provider action", flush=True)
        finally:
            for engine in engines:
                engine.dispose()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", action="store_true")
    args = parser.parse_args()
    for secured in ((False,) if args.browser else (False, True)):
        run(secured, browser=args.browser)
