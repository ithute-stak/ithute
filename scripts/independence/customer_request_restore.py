"""Local requester ticket creation, exact recovery, rollback and concurrency.

No connection arguments, existing databases, network providers or real
communications. All ticket contents and authentication are synthetic.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from secrets import token_hex, token_urlsafe
from threading import Barrier
from time import time
from uuid import UUID, uuid4
import json

from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from ithute_customer_operations import create_app, storage as m
from ithute_customer_operations.service import Customers
from ithute_customer_operations.ticket_request import ticket_identity
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize
from ithute_shared.security import ProductSecurity, initialize as controls
from .fixture_login import configured_fixture_login, fixture_login
from .rehearse import disposable, snapshot
from .measure_tenant_sessions import _loopback

PRODUCT = "customer_operations"
ROOT = "/api/v1/" + PRODUCT
BUILD = Path(__file__).resolve().parents[2] / "products" / PRODUCT / "frontend/build/web"
TABLES = {name: (PRODUCT, name) for name in ("support_tickets", "notifications", "audit")}
FIELDS = dict(subject="Synthetic support", category="technical",
              description="Review this disposable request", priority="normal")


def request_path(tenant):
    return f"{ROOT}/tenants/{tenant}/ticket-request"


def verified(response, code=200):
    assert response.status_code == code, (response.request.method, response.request.url.path, response.status_code)
    if code == 200:
        assert "no-store" in response.headers["cache-control"]
    return response.json()


def read(client, path, headers, key):
    return client.get(path + "/receipt", headers=headers, params={"request_id": key})


def payload(priority="normal"):
    return dict(FIELDS, priority=priority, request_id=str(uuid4()))


def delta(before, after, receipt):
    assert before.keys() == after.keys()
    for table in before.keys() - set(TABLES.values()):
        assert before[table] == after[table], table
    added = {}
    for name, table in TABLES.items():
        assert len(after[table]) == len(before[table]) + 1
        assert set(before[table]).issubset(after[table])
        new, = set(after[table]) - set(before[table])
        added[name] = json.loads(new)
    ticket, notice, event = (added[n] for n in ("support_tickets", "notifications", "audit"))
    assert {key: ticket[key] for key in FIELDS} == {key: receipt[key] for key in FIELDS}
    assert (ticket["id"], ticket["ticket_number"], ticket["tenant_id"], ticket["created_by_user_id"],
            ticket["status"], ticket["assigned_to_user_id"], ticket["closed_at"]) == (
        receipt["ticket_id"], receipt["ticket_number"], receipt["tenant_id"], receipt["requester_id"],
        "open", None, None)
    assert (notice["tenant_id"], notice["user_id"], notice["category"], notice["message"]) == (
        receipt["tenant_id"], receipt["requester_id"], "support", receipt["subject"])
    assert (event["id"], event["tenant_id"], event["actor_user_id"], event["action"],
            event["resource_type"], event["resource_id"]) == (
        receipt["audit_id"], receipt["tenant_id"], receipt["requester_id"], "support.ticket.create",
        "support_ticket", receipt["ticket_id"])


@contextmanager
def restricted(engine):
    role, password = "customer_request_fixture", token_hex(32)
    with engine.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB NOINHERIT PASSWORD '{password}'")
        db.exec_driver_sql("REVOKE CONNECT ON DATABASE customer_request_source, customer_request_auth, customer_request_cross, customer_request_partial FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE customer_request_restore TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA customer_operations TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA customer_operations TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (tenant_id) ON customer_operations.accounts TO {role}")
        for table in TABLES:
            db.exec_driver_sql(f"GRANT INSERT ON customer_operations.{table} TO {role}")
    runtime = create_engine(engine.url.set(username=role, password=password), hide_parameters=True)
    try:
        with runtime.connect() as db:
            assert db.scalar(text("SELECT current_user")) == role
            assert not db.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user"))
            assert not db.scalar(text("SELECT has_schema_privilege(current_user,'customer_operations','CREATE')"))
            for suffix in ("source", "auth", "cross", "partial"):
                assert not db.scalar(text("SELECT has_database_privilege(current_user,:d,'CONNECT')"),
                                     {"d": "customer_request_" + suffix})
            for table in (*TABLES, "support_ticket_messages"):
                for permission in ("UPDATE", "DELETE", "TRUNCATE"):
                    assert not db.scalar(text("SELECT has_table_privilege(current_user,:t,:p)"),
                                         {"t": PRODUCT + "." + table, "p": permission})
            assert not db.scalar(text("SELECT has_table_privilege(current_user,'customer_operations.support_ticket_messages','INSERT')"))
        yield runtime
    finally:
        runtime.dispose()


def app(engine, login, tenants, *, licensed=True, browser=False):
    def unused(*_):
        raise AssertionError("Unrelated provider requested")
    api = create_app(verify=login, service=Customers(sessionmaker(engine), unused, unused, unused))
    ProductLicenses(PRODUCT, {"local": {PRODUCT: ["read", "review"]}},
        [Subscription(str(org), "local", "active" if licensed else "canceled", 0, int(time()) + 1800)
         for org in tenants], required={"customer.read": "read", "platform.owner": "review"}).install(api)

    @api.middleware("http")
    async def lost_reply(request, call_next):
        response = await call_next(request)
        if (request.method == "POST" and request.url.path.endswith("/ticket-request")
                and response.status_code == 200 and (browser or request.headers.get("x-fixture-lost") == "yes")):
            return JSONResponse({"detail": "Synthetic unavailable reply"}, status_code=503,
                                headers={"Cache-Control": "private, no-store"})
        return response

    if browser:
        api.mount("/", StaticFiles(directory=BUILD, html=True), name="web")
    return api


def run(secured, *, browser=False, client_factory=TestClient):
    assert not (secured and browser)
    with disposable() as (fresh, pg):
        engines = [fresh("customer_request_" + part) for part in
                   ("source", "restore", "auth", "cross", "partial")]
        source, restored, auth, cross, partial = engines
        try:
            m.initialize(source)
            initialize(auth, PRODUCT)
            initialize(cross, "hardware")
            org, foreign = uuid4(), uuid4()
            tenants = (org, foreign)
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
            for name, tenant, permissions in (
                ("requester", org, ["customer.read"]),
                ("history", org, ["customer.read"]),
                ("peer", org, ["customer.read"]),
                ("owner", org, ["customer.read", "platform.owner"]),
                ("owner_only", org, ["platform.owner"]),
                ("foreign", foreign, ["customer.read"]),
            ):
                subject, password = uuid4(), token_urlsafe(24)
                login.provision(str(tenant), str(subject), name, permissions, password=password)
                if secured:
                    security.enroll(str(tenant), str(subject), "fixture")
                actors[name] = (tenant, subject, password)
            cross_password = token_urlsafe(24)
            other_login.provision(str(org), str(uuid4()), "cross", ["hardware.read"], password=cross_password)
            cross_token = other_login.local(str(org), "cross", cross_password)["token"]
            cross_header = {"Authorization": "Bearer " + cross_token}

            def signin(client, name):
                tenant, actor, password = actors[name]
                result = fixture_login(client, ROOT + "/auth/login",
                    dict(tenant=str(tenant), username=name, password=password), seed=seed)
                token = result.json()["token"]
                current = login.resolve(token)
                assert (current.tenant, current.subject) == (str(tenant), str(actor))
                return {"Authorization": "Bearer " + token}

            scope = request_path(org)
            with client_factory(app(source, login, tenants)) as client:
                history = signin(client, "history")
                owner = signin(client, "owner")
                foreign_h = signin(client, "foreign")
                old_request = payload("urgent")
                prior = verified(client.post(scope, headers=history, json=old_request))
                other = verified(client.post(request_path(foreign), headers=foreign_h, json=payload("low")))
                # Existing operator operations remain compatible; the historical
                # requester receipt still reports exact original urgent priority.
                assert client.patch(f"{ROOT}/tenants/{org}/tickets/{prior['ticket_id']}", headers=owner,
                    json={"status": "resolved", "priority": "low"}).status_code == 200
                assert verified(read(client, scope, history, old_request["request_id"])) == prior
            before = snapshot(source)
            pg("pg_dump", "-Fc", "--schema=customer_operations", "-f", "request.dump", "customer_request_source")
            pg("pg_restore", "-e", "-1", "-d", "customer_request_restore", "request.dump")
            assert snapshot(restored) == before
            pg("pg_dump", "-Fc", "--schema=customer_operations", "--exclude-table-data=customer_operations.audit",
               "-f", "missing-history.dump", "customer_request_source")
            pg("pg_restore", "-e", "-1", "-d", "customer_request_partial", "missing-history.dump")
            incomplete = snapshot(partial)
            assert incomplete.keys() == before.keys()
            for table in before:
                assert incomplete[table] == ([] if table == TABLES["audit"] else before[table])
            with client_factory(app(partial, login, tenants)) as client:
                assert read(client, scope, history, old_request["request_id"]).status_code == 409
                assert client.post(scope, headers=history, json=old_request).status_code == 409
            assert snapshot(partial) == incomplete

            with restricted(restored) as runtime:
                if browser:
                    from .customer_request_browser import exercise_browser
                    with _loopback(app(runtime, login, tenants, browser=True)) as origin:
                        receipt = exercise_browser(origin, org, actors["requester"][2], login)
                    delta(before, snapshot(restored), receipt)
                    with client_factory(app(runtime, login, tenants)) as cleanup:
                        for headers in (history, owner, foreign_h):
                            assert cleanup.post(ROOT + "/auth/logout", headers=headers).status_code == 200
                else:
                    with client_factory(app(runtime, login, tenants), raise_server_exceptions=False) as client:
                        requester = signin(client, "requester")
                        peer = signin(client, "peer")
                        owner_only = signin(client, "owner_only")
                        assert verified(read(client, scope, history, old_request["request_id"])) == prior
                        assert verified(read(client, request_path(foreign), foreign_h, other["request_id"])) == other
                        assert read(client, scope, requester, old_request["request_id"]).status_code == 404
                        assert read(client, scope, foreign_h, old_request["request_id"]).status_code == 403
                        assert read(client, scope, cross_header, old_request["request_id"]).status_code in (401, 403)
                        assert read(client, scope, owner_only, old_request["request_id"]).status_code == 403
                        with client_factory(app(runtime, login, tenants, licensed=False)) as denied:
                            assert denied.post(scope, headers=requester, json=payload()).status_code == 403
                        failed = payload()
                        key = ticket_identity(org, actors["requester"][1], UUID(failed["request_id"]))
                        with restored.begin() as db:
                            db.exec_driver_sql(f"ALTER TABLE customer_operations.audit ADD CONSTRAINT synthetic_request_failure CHECK (resource_id <> '{key}') NOT VALID")
                        assert client.post(scope, headers=requester, json=failed).status_code == 500
                        assert snapshot(restored) == before
                        assert read(client, scope, requester, failed["request_id"]).status_code == 404
                        with restored.begin() as db:
                            db.exec_driver_sql("ALTER TABLE customer_operations.audit DROP CONSTRAINT synthetic_request_failure")
                        assert snapshot(restored) == before
                        same = payload()
                        barrier = Barrier(2)
                        def submit(_):
                            with client_factory(app(runtime, login, tenants)) as competing:
                                barrier.wait(timeout=10)
                                return verified(competing.post(scope, headers=requester, json=same))
                        with ThreadPoolExecutor(max_workers=2) as pool:
                            first, second = list(pool.map(submit, range(2)))
                        assert first == second
                        delta(before, snapshot(restored), first)
                        before_lost = snapshot(restored)
                        uncertain = payload("high")
                        assert client.post(scope, headers={**requester, "x-fixture-lost": "yes"},
                                           json=uncertain).status_code == 503
                        receipt = verified(read(client, scope, requester, uncertain["request_id"]))
                        delta(before_lost, snapshot(restored), receipt)
                        stable = snapshot(restored)
                        assert verified(client.post(scope, headers=requester, json=uncertain)) == receipt
                        assert client.post(scope, headers=requester,
                                           json=dict(uncertain, priority="low")).status_code == 409
                        assert read(client, scope, peer, uncertain["request_id"]).status_code == 404
                        assert read(client, request_path(foreign), foreign_h, uncertain["request_id"]).status_code == 404
                        assert snapshot(restored) == stable
                        for headers in (history, owner, foreign_h, requester, peer, owner_only):
                            assert client.post(ROOT + "/auth/logout", headers=headers).status_code == 200
                        assert read(client, scope, requester, uncertain["request_id"]).status_code == 401
                assert snapshot(source) == before
                assert snapshot(partial) == incomplete
            other_login.logout(cross_token)
            assert other_login.resolve(cross_token) is None
            print(f"Customer request restricted restored workflow passed: Security={secured}; browser={browser}; "
                  "exact requester receipt, historical priority, full store, no external provider", flush=True)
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
