"""Exact new support claim receipts on restored disposable PostgreSQL and Flutter.

The fixture never connects externally. Authentication stays in a separate
disposable database. Directory responses are synthetic and no notes/messages
leave this local store.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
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

from ithute_customer_operations import create_app, storage as m
from ithute_customer_operations.service import Customers
from ithute_shared.licensing import ProductLicenses, Subscription
from .fixture_login import configured_fixture_login
from ithute_shared.login import initialize

from .browser_controls import (
    enter_field, reply, require_visible_review, run_local, sign_in, sign_out,
    track_compiled_fonts, verify_compiled_fonts,
)
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .customer_claim_delta import exact_delta

PRODUCT = "customer_operations"
ROOT = "/api/v1/" + PRODUCT
BUILD = Path(__file__).resolve().parents[2] / "products" / PRODUCT / "frontend/build/web"


@contextmanager
def restricted(engine):
    role, password = "customer_claim_fixture", token_hex(32)
    with engine.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{password}'")
        db.exec_driver_sql("REVOKE CONNECT ON DATABASE customer_claim_source, customer_claim_auth FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE customer_claim_restore TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA customer_operations TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA customer_operations TO {role}")
        # PostgreSQL requires an UPDATE privilege to acquire row locks.
        db.exec_driver_sql(f"GRANT UPDATE (tenant_id) ON customer_operations.accounts TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (assigned_to_user_id, updated_at) ON customer_operations.support_tickets TO {role}")
        db.exec_driver_sql(f"GRANT INSERT ON customer_operations.audit TO {role}")
    runtime = create_engine(engine.url.set(username=role, password=password), hide_parameters=True)
    try:
        with runtime.connect() as db:
            assert db.scalar(text("SELECT current_user")) == role
            assert not db.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user"))
            assert not db.scalar(text("SELECT has_schema_privilege(current_user, 'customer_operations', 'CREATE')"))
            assert not db.scalar(text("SELECT has_database_privilege(current_user, 'customer_claim_source', 'CONNECT')"))
            assert not db.scalar(text("SELECT has_database_privilege(current_user, 'customer_claim_auth', 'CONNECT')"))
            for table in ("audit", "support_ticket_messages"):
                for privilege in ("UPDATE", "DELETE", "TRUNCATE"):
                    assert not db.scalar(text("SELECT has_table_privilege(current_user, :tbl, :p)"),
                                         {"tbl": "customer_operations." + table, "p": privilege})
            assert not db.scalar(text("SELECT has_column_privilege(current_user, 'customer_operations.support_tickets', 'tenant_id', 'UPDATE')"))
        yield runtime
    finally:
        runtime.dispose()




def run(browser=True, *, client_factory=TestClient):
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored, auth = [fresh("customer_claim_" + suffix)
                                   for suffix in ("source", "restore", "auth")]
        for engine in (source, restored, auth):
            stack.callback(engine.dispose)
        m.initialize(source)
        initialize(auth, PRODUCT)
        login = configured_fixture_login(PRODUCT, auth)
        tenant, foreign = uuid4(), uuid4()
        subjects = {name: uuid4() for name in ("operator", "peer", "member", "foreign")}
        passwords = {name: token_urlsafe(24) for name in subjects}
        for name, subject in subjects.items():
            rights = ["customer.read"] if name == "member" else ["customer.read", "platform.owner"]
            login.provision(str(foreign if name == "foreign" else tenant), str(subject), name,
                            rights, password=passwords[name])
        with sessionmaker(source).begin() as db:
            db.add_all(m.Account(tenant_id=key) for key in (tenant, foreign))
        offline, directory_calls = Event(), []
        def staff(org, actor):
            directory_calls.append((org, actor))
            if offline.is_set():
                raise OSError("Synthetic staff directory unavailable")
            return (org == tenant and actor in (subjects["operator"], subjects["peer"])
                    or org == foreign and actor == subjects["foreign"])
        def unused(*_):
            raise AssertionError("Unrelated provider requested")
        committed = []
        def app_for(engine, *, licensed=True, lose=False):
            app = create_app(verify=login, service=Customers(sessionmaker(engine), unused, unused, staff))
            ProductLicenses(PRODUCT, {"local": {PRODUCT: ["read", "review"]}}, [
                Subscription(str(org), "local", "active", 0, int(time()) + 1800 if licensed else 1)
                for org in (tenant, foreign)], required={
                    "customer.read": "read", "platform.owner": "review",
                }).install(app)
            if lose:
                @app.middleware("http")
                async def unavailable(request, call_next):
                    response = await call_next(request)
                    if (request.method == "POST" and request.url.path == claim
                            and response.status_code == 200):
                        committed.append(200)
                        offline.set()
                        return JSONResponse({"detail": "Synthetic reply unavailable"}, status_code=503)
                    return response
            return app
        headers = {name: {"Authorization": "Bearer " + login.local(
            str(foreign if name == "foreign" else tenant), name, passwords[name])["token"]}
                   for name in subjects}
        base = f"{ROOT}/tenants/{tenant}"
        claim = base + "/ticket-assignment"
        foreign_base = f"{ROOT}/tenants/{foreign}"
        def add(client, label, *, org=base, actor="member"):
            result = client.post(org + "/tickets", headers=headers[actor], json={
                "subject": "Synthetic " + label, "category": "support",
                "description": "Disposable support workflow fixture", "priority": "urgent",
            })
            assert result.status_code == 201, result.status_code
            return result.json()
        def review(client, ticket, actor="operator"):
            response = client.get(claim, params={"number": ticket["ticket_number"]}, headers=headers[actor])
            assert response.status_code == 200, response.status_code
            return response.json()
        def receipt(client, ticket, actor="operator", *, path=claim):
            return client.get(path + "/receipt", params={"number": ticket["ticket_number"]}, headers=headers[actor])
        def assign(client, reviewed, actor="operator"):
            return client.post(claim, json=reviewed, headers=headers[actor])
        with client_factory(app_for(source)) as client:
            prior = add(client, "prior")
            prior_review = review(client, prior)
            prior_save = assign(client, prior_review)
            assert prior_save.status_code == 200
            prior_receipt = prior_save.json()
            target = add(client, "target")
            race = add(client, "race")
            rollback = add(client, "rollback")
            add(client, "foreign", org=foreign_base, actor="foreign")
            for body, path in (("Synthetic private note", "/notes"), ("Synthetic customer update", "/messages")):
                response = client.post(base + "/tickets/" + target["id"] + path,
                                       headers=headers["operator"], json={"body": body})
                assert response.status_code == 201
        baseline = snapshot(source)
        pg("pg_dump", "-Fc", "--schema=customer_operations", "-f", "claim.dump", "customer_claim_source")
        pg("pg_restore", "-e", "-1", "-d", "customer_claim_restore", "claim.dump")
        assert snapshot(restored) == baseline
        with restricted(restored) as runtime:
            app = app_for(runtime)
            with client_factory(app, raise_server_exceptions=False) as client:
                offline.set()
                count = len(directory_calls)
                assert receipt(client, prior).json() == prior_receipt
                assert receipt(client, prior, "member").status_code == 403
                assert receipt(client, prior, "peer").status_code == 409
                assert receipt(client, prior, "foreign").status_code == 403
                assert receipt(client, prior, "foreign", path=foreign_base + "/ticket-assignment").status_code == 404
                with client_factory(app_for(runtime, licensed=False)) as denied:
                    assert receipt(denied, prior).status_code == 403
                assert len(directory_calls) == count and snapshot(restored) == baseline
                offline.clear()
                checked = review(client, rollback)
                # Force a late insert failure inside the same claim transaction.
                with restored.begin() as db:
                    db.exec_driver_sql(f"ALTER TABLE customer_operations.audit ADD CONSTRAINT synthetic_claim_failure CHECK (resource_id <> '{rollback['id']}') NOT VALID")
                assert assign(client, checked).status_code == 500
                assert snapshot(restored) == baseline
                with restored.begin() as db:
                    db.exec_driver_sql("ALTER TABLE customer_operations.audit DROP CONSTRAINT synthetic_claim_failure")
                reviewed = [review(client, race, actor) for actor in ("operator", "peer")]
                barrier = Barrier(2)
                def compete(index):
                    barrier.wait(timeout=5)
                    return assign(client, reviewed[index], ("operator", "peer")[index])
                with ThreadPoolExecutor(max_workers=2) as pool:
                    outcomes = list(pool.map(compete, range(2)))
                assert sorted(result.status_code for result in outcomes) == [200, 409]
                winner = next(result.json() for result in outcomes if result.status_code == 200)
                exact_delta(baseline, snapshot(restored), winner)
            before = snapshot(restored)
            expected = None
            if browser:
                verify_compiled_fonts(BUILD)
                app = app_for(runtime, lose=True)
                app.mount("/", StaticFiles(directory=BUILD, html=True))
                with _loopback(app) as origin:
                    def exercise(page, origin):
                        nonlocal expected
                        fonts = track_compiled_fonts(page, origin)
                        token = sign_in(page, origin, ROOT, str(tenant), passwords["operator"], login)
                        def button(label):
                            return page.get_by_role("button", name=label, exact=True)
                        def fill_ticket():
                            field = page.locator('flt-semantics input[aria-label^="Ticket number"]')
                            field.wait_for(state="visible")
                            field.scroll_into_view_if_needed()
                            enter_field(page, field, target["ticket_number"], obscured=False)
                        fill_ticket()
                        query = "?number=" + target["ticket_number"]
                        with reply(page, origin, claim + query, "GET") as read:
                            button("Check ticket").click()
                        assert read.value.status == 200
                        expected = read.value.json()
                        assert expected["priority"] == "urgent" and expected["messages"] == 2
                        require_visible_review(page, button("Assign to me"), [
                            f"{target['ticket_number']} is open and unassigned. Priority urgent.",
                            f"Revision {expected['revision']} · 2 messages",
                        ])
                        with reply(page, origin, claim, "POST") as save:
                            button("Assign to me").click()
                        assert save.value.status == 503 and save.value.request.post_data_json == expected
                        require_visible_review(page, button("Check recorded assignment"), [
                            "Assignment unconfirmed after an unavailable reply. Check recorded assignment before retrying.",
                        ])
                        count = len(directory_calls)
                        with reply(page, origin, claim + "/receipt" + query, "GET") as recovered:
                            button("Check recorded assignment").click()
                        assert recovered.value.status == 200
                        record = recovered.value.json()
                        assert record == expected | {"assigned": True, "audit_id": record["audit_id"]}
                        visible_receipt = [
                            "Recorded support assignment", f"Ticket {target['ticket_number']}",
                            f"Priority urgent · reviewed revision {expected['revision']} · 2 messages",
                            f"Assignment reference {record['audit_id']}",
                        ]
                        require_visible_review(page, button("Check recorded assignment"), visible_receipt)
                        assert not button("Assign to me").count()
                        sign_out(page, origin, ROOT, token, login)
                        second = sign_in(page, origin, ROOT, str(tenant), passwords["operator"], login)
                        fill_ticket()
                        with reply(page, origin, claim + "/receipt" + query, "GET") as fresh_receipt:
                            button("Check recorded assignment").click()
                        assert fresh_receipt.value.status == 200 and fresh_receipt.value.json() == record
                        require_visible_review(page, button("Check recorded assignment"), visible_receipt)
                        assert not button("Assign to me").count()
                        assert len(directory_calls) == count and offline.is_set() and committed == [200]
                        sign_out(page, origin, ROOT, second, login)
                        fonts()
                        expected = record
                    run_local(ROOT, (origin,), exercise, [200, 503, 200, 200, 200])
            else:
                # The HTTP-only installed workflow exercises the same
                # committed unavailable reply and GET-only receipt as the UI.
                with client_factory(app_for(runtime, lose=True)) as client:
                    payload = review(client, target)
                    result = assign(client, payload)
                    assert result.status_code == 503
                    assert committed == [200] and offline.is_set()
                    count = len(directory_calls)
                    recovered = receipt(client, target)
                    assert recovered.status_code == 200
                    assert "no-store" in recovered.headers["cache-control"]
                    expected = recovered.json()
                    assert expected == payload | {"assigned": True, "audit_id": expected["audit_id"]}
                    assert len(directory_calls) == count
            exact_delta(before, snapshot(restored), expected)
            committed_state = snapshot(restored)
            with client_factory(app_for(runtime)) as client:
                assert receipt(client, target).json() == expected
                assert assign(client, {key: value for key, value in expected.items()
                                       if key not in ("audit_id", "assigned")}).status_code == 409
                assert receipt(client, target, "peer").status_code == 409
            assert snapshot(restored) == committed_state
            assert snapshot(source) == baseline
        for header in headers.values():
            token = header["Authorization"].removeprefix("Bearer ")
            login.logout(token)
            assert login.resolve(token) is None
        print("Customer support claim: restored restricted PostgreSQL, rollback, one-winner race, exact receipt and whole-store reconciliation passed", flush=True)
        if browser:
            print("Compiled Customer Operations claim passed masked committed 503, exact review, GET-only recovery and fresh sign-in", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--http-only", action="store_true")
    run(browser=not parser.parse_args().http_only)
