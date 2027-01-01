"""Reviewed local disabled inventory, restricted restore, and compiled receipt.

All databases and the HTTP service bind to disposable loopback fixtures. No
operation calls a provider, enables a registered server, or provisions anything.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from pathlib import Path
from secrets import token_hex, token_urlsafe
from threading import Barrier
from time import time
from uuid import uuid4, UUID

from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from ithute_operations import create_app, storage as m
from ithute_operations.service import Operations, Policy
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize
from ithute_shared.login.storage import accounts
from .browser_controls import (enter_field, reply,
    require_visible_review, run_local, sign_in, sign_out,
    track_compiled_fonts, verify_compiled_fonts)
from .measure_tenant_sessions import _loopback
from .operations_inventory_delta import exact_delta
from .rehearse import disposable, snapshot

PRODUCT = "operations"
ROOT = "/api/v1/" + PRODUCT
BUILD = Path(__file__).resolve().parents[2] / "products/operations/frontend/build/web"


@contextmanager
def restricted(restored):
    role, password = "inventory_fixture", token_hex(32)
    with restored.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{password}'")
        db.exec_driver_sql("REVOKE CONNECT ON DATABASE inventory_source, inventory_auth, inventory_cross_auth FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE inventory_restore TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA operations TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA operations TO {role}")
        # An account row lock requires one UPDATE column permission.
        db.exec_driver_sql(f"GRANT UPDATE (tenant_id) ON operations.accounts TO {role}")
        db.exec_driver_sql(f"GRANT INSERT ON operations.servers, operations.audit TO {role}")
    runtime = create_engine(restored.url.set(username=role, password=password), hide_parameters=True)
    try:
        with runtime.connect() as db:
            assert db.scalar(text("SELECT current_user")) == role
            assert not db.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user"))
            assert not db.scalar(text("SELECT has_schema_privilege(current_user,'operations','CREATE')"))
            for database in ("inventory_source", "inventory_auth", "inventory_cross_auth"):
                assert not db.scalar(text("SELECT has_database_privilege(current_user,:db,'CONNECT')"), {"db": database})
            for table in ("servers", "audit", "samples", "incidents", "reviews"):
                for privilege in ("UPDATE", "DELETE", "TRUNCATE"):
                    assert not db.scalar(text("SELECT has_table_privilege(current_user,:t,:p)"),
                                         {"t": "operations." + table, "p": privilege})
                for privilege in ("INSERT",):
                    assert db.scalar(text("SELECT has_table_privilege(current_user,:t,:p)"),
                                     {"t": "operations." + table, "p": privilege}) == (table in {"servers", "audit"})
        yield runtime
    finally:
        runtime.dispose()


def exercise(*, secured=False, browser=False):
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored, auth, cross_auth = [fresh("inventory_" + name) for name in ("source", "restore", "auth", "cross_auth")]
        for engine in (source, restored, auth, cross_auth):
            stack.callback(engine.dispose)
        m.initialize(source)
        initialize(auth, PRODUCT)
        initialize(cross_auth, "hardware")
        security = None
        if secured:
            from ithute_shared.security import ProductSecurity, initialize as controls
            controls(auth, PRODUCT)
            security = ProductSecurity(PRODUCT, auth)
        login = ProductLogin(PRODUCT, auth, security=security)
        tenant, foreign = uuid4(), uuid4()
        subjects = {actor: uuid4() for actor in ("operator", "peer", "member", "foreign")}
        passwords = {actor: token_urlsafe(24) for actor in subjects}
        tenants = {actor: foreign if actor == "foreign" else tenant for actor in subjects}
        rights = {actor: ["operations.read"] if actor == "member" else
                  ["operations.read", "operations.manage"] for actor in subjects}
        for actor in subjects:
            login.provision(str(tenants[actor]), str(subjects[actor]), actor,
                            rights[actor], password=passwords[actor])
        headers = {actor: {"Authorization": "Bearer " + login.local(
            str(tenants[actor]), actor, passwords[actor])["token"]} for actor in subjects}
        # A token from another independent product must remain foreign even
        # with matching synthetic tenant/actor IDs and permission names.
        cross_login = ProductLogin("hardware", cross_auth)
        cross_secret = token_urlsafe(24)
        cross_login.provision(str(tenant), str(subjects["operator"]), "operator",
                              rights["operator"], password=cross_secret)
        cross_token = cross_login.local(str(tenant), "operator", cross_secret)["token"]
        cross_headers = {"Authorization": "Bearer " + cross_token}
        with sessionmaker(source).begin() as db:
            db.add_all(m.Account(tenant_id=org) for org in (tenant, foreign))
        base = f"{ROOT}/tenants/{tenant}"
        other_base = f"{ROOT}/tenants/{foreign}"
        target = base + "/inventory-registration"
        other_target = other_base + "/inventory-registration"
        committed, provider_calls = [], []

        def unavailable(*_):
            provider_calls.append("unexpected")
            raise AssertionError("Registration must not contact a provider")

        def app_for(engine, *, licensed=True, lose=False):
            app = create_app(verify=login, service=Operations(sessionmaker(engine), unavailable,
                Policy(backup_max_age_seconds=3600, backup_offsite_max_age_seconds=3600,
                       backup_require_offsite=False, operations_slo_target=0.99)))
            ProductLicenses(PRODUCT, {"local": {PRODUCT: ["monitor"]}}, [
                Subscription(str(org), "local", "active", 0, int(time())+1800 if licensed else 1)
                for org in (tenant, foreign)], required={
                    "operations.read": "monitor", "operations.manage": "monitor",
                }).install(app)
            if lose:
                @app.middleware("http")
                async def lose_reply(request, call_next):
                    response = await call_next(request)
                    if request.method == "POST" and request.url.path == target:
                        committed.append(response.status_code)
                        if response.status_code == 200:
                            return JSONResponse({"detail": "Synthetic committed reply unavailable"}, 503)
                    return response
            return app

        def payload(label, *, role="storage"):
            return dict(request_id=str(uuid4()), name="Synthetic " + label,
                        hostname=f"{label}.example.invalid", region="lesotho", role=role)

        def save(client, body, actor="operator", path=target):
            return client.post(path, json=body, headers=headers[actor])

        def read(client, body, actor="operator", path=target):
            return client.get(path, params={"request_id": body["request_id"]}, headers=headers[actor])

        def receipt(response, body, org=tenant):
            assert response.status_code == 200, response.status_code
            assert "no-store" in response.headers["cache-control"]
            result = response.json()
            assert result == dict(body, tenant_id=str(org), server_id=body["request_id"],
                                  status="disabled", audit_id=result["audit_id"])
            assert UUID(result["audit_id"]).version == 4
            return result

        prior = payload("prior")
        peer_prior = payload("peer")
        same_host_other = dict(prior, request_id=str(uuid4()), name="Synthetic foreign")
        with TestClient(app_for(source)) as client:
            first = receipt(save(client, prior), prior)
            peer_first = receipt(save(client, peer_prior, "peer"), peer_prior)
            other_first = receipt(save(client, same_host_other, "foreign", other_target),
                                  same_host_other, foreign)
            legacy = client.post(base + "/servers", json={
                "name": "Synthetic legacy", "hostname": "legacy.example.invalid"},
                headers=headers["operator"])
            assert legacy.status_code == 201
            assert read(client, {"request_id": legacy.json()["id"]}).status_code == 404
        original = snapshot(source)
        pg("pg_dump", "-Fc", "--schema=operations", "-f", "inventory.dump", "inventory_source")
        pg("pg_restore", "-e", "-1", "-d", "inventory_restore", "inventory.dump")
        assert snapshot(restored) == original
        with restricted(restored) as runtime:
            app = app_for(runtime)
            with TestClient(app, raise_server_exceptions=False) as client:
                assert receipt(read(client, prior), prior) == first
                assert receipt(read(client, peer_prior, "peer"), peer_prior) == peer_first
                assert receipt(read(client, same_host_other, "foreign", other_target),
                               same_host_other, foreign) == other_first
                assert read(client, prior, "peer").status_code == 404
                assert read(client, prior, "member").status_code == 403
                assert read(client, prior, "foreign").status_code == 403
                assert read(client, prior, "foreign", other_target).status_code == 404
                assert client.get(target, params={"request_id": prior["request_id"]}).status_code == 401
                assert client.get(target, params={"request_id": prior["request_id"]},
                                  headers=cross_headers).status_code == 401
                assert client.post(target, json=payload("cross-product"), headers=cross_headers).status_code == 401
                assert save(client, prior, "member").status_code == 403
                assert save(client, prior, "foreign", other_target).status_code == 409
                assert save(client, prior).status_code == 409
                assert save(client, dict(prior, request_id=str(uuid4()))).status_code == 409
                with TestClient(app_for(runtime, licensed=False)) as denied:
                    assert read(denied, prior).status_code == 403
                    assert save(denied, payload("unlicensed")).status_code == 403
                assert snapshot(restored) == original and not provider_calls
                rollback = payload("rollback")
                with restored.begin() as db:
                    db.exec_driver_sql(f"ALTER TABLE operations.audit ADD CONSTRAINT inventory_rollback CHECK (reference <> '{rollback['request_id']}') NOT VALID")
                assert save(client, rollback).status_code == 503
                assert read(client, rollback).status_code == 404
                assert snapshot(restored) == original
                with restored.begin() as db:
                    db.exec_driver_sql("ALTER TABLE operations.audit DROP CONSTRAINT inventory_rollback")
                race = [payload("race"), payload("race", role="backup")]
                ready = Barrier(2)
                def compete(index):
                    with TestClient(app) as contender:
                        ready.wait(timeout=10)
                        return save(contender, race[index], ("operator", "peer")[index])
                with ThreadPoolExecutor(max_workers=2) as pool:
                    outcomes = list(pool.map(compete, range(2)))
                assert sorted(result.status_code for result in outcomes) == [200, 409]
                winner = next(i for i, result in enumerate(outcomes) if result.status_code == 200)
                chosen = ("operator", "peer")[winner]
                exact = receipt(outcomes[winner], race[winner])
                after_race = snapshot(restored)
                exact_delta(original, after_race, exact, subjects[chosen])
                assert receipt(read(client, race[winner], chosen), race[winner]) == exact
                assert read(client, race[1-winner], ("operator", "peer")[1-winner]).status_code == 404
                assert save(client, race[winner], chosen).status_code == 409
                assert snapshot(restored) == after_race
                with auth.begin() as db:
                    db.execute(accounts.update().where(accounts.c.subject == str(subjects["peer"])).values(active=False))
                assert read(client, peer_prior, "peer").status_code in (401, 403)
                assert read(client, prior).json() == first
            expected = None
            before = snapshot(restored)
            if browser:
                verify_compiled_fonts(BUILD)
                instance = app_for(runtime, lose=True)
                instance.mount("/", StaticFiles(directory=BUILD, html=True))
                with _loopback(instance) as origin:
                    def drive(page, origin):
                        nonlocal expected
                        fonts = track_compiled_fonts(page, origin)
                        token = sign_in(page, origin, ROOT, str(tenant), passwords["operator"], login)
                        button = lambda label: page.get_by_role("button", name=label, exact=True)
                        field = lambda label: page.get_by_role("textbox", name=label, exact=False).first
                        for label, value in (("Inventory name", "Synthetic browser"),
                                             ("Inventory hostname", "browser.example.invalid")):
                            editor = field(label)
                            editor.scroll_into_view_if_needed()
                            enter_field(page, editor, value, obscured=False)
                        editor = field("Inventory region")
                        editor.scroll_into_view_if_needed()
                        enter_field(page, editor, "maseru", obscured=False)
                        button("Review disabled registration").click()
                        confirm = button("Confirm disabled registration")
                        visible_fields = ["Name · Synthetic browser", "Hostname · browser.example.invalid",
                                          "Region · maseru", "Role · application", "Status · disabled"]
                        require_visible_review(page, confirm, ["Check disabled registration", *visible_fields])
                        # Inspect the real exact reference displayed before the POST.
                        label = page.locator('flt-semantics[aria-label^="Reference · "]')
                        label.wait_for(state="visible")
                        reference = label.get_attribute("aria-label").removeprefix("Reference · ")
                        assert UUID(reference).version == 4
                        require_visible_review(page, confirm, [f"Reference · {reference}"])
                        body = dict(request_id=reference, name="Synthetic browser",
                                    hostname="browser.example.invalid", region="maseru", role="application")
                        with reply(page, origin, target, "POST") as saved:
                            confirm.click()
                        assert saved.value.status == 503 and saved.value.request.post_data_json == body
                        require_visible_review(page, button("Check stored registration"), [
                            "Registration unconfirmed. Retain the reference and check stored registration; do not repeat the save.",
                            f"Reference · {reference}",
                        ])
                        query = target + "?request_id=" + reference
                        with reply(page, origin, query, "GET") as recovered:
                            button("Check stored registration").click()
                        assert recovered.value.status == 200
                        expected = recovered.value.json()
                        assert expected == dict(body, tenant_id=str(tenant), server_id=reference,
                                                status="disabled", audit_id=expected["audit_id"])
                        assert UUID(expected["audit_id"]).version == 4
                        exact_labels = ["Stored disabled registration", *visible_fields,
                                        f"Reference · {reference}", f"Audit reference · {expected['audit_id']}"]
                        require_visible_review(page, button("Start another registration"), exact_labels)
                        assert not confirm.count()
                        sign_out(page, origin, ROOT, token, login)
                        second = sign_in(page, origin, ROOT, str(tenant), passwords["operator"], login)
                        editor = field("Registration reference")
                        editor.scroll_into_view_if_needed()
                        enter_field(page, editor, reference, obscured=False)
                        with reply(page, origin, query, "GET") as fresh_receipt:
                            button("Find stored registration").click()
                        assert fresh_receipt.value.status == 200 and fresh_receipt.value.json() == expected
                        require_visible_review(page, button("Start another registration"), exact_labels)
                        assert not confirm.count() and committed == [200] and not provider_calls
                        sign_out(page, origin, ROOT, second, login)
                        fonts()
                    run_local(ROOT, (origin,), drive, [200, 503, 200, 200, 200])
            else:
                with TestClient(app_for(runtime)) as client:
                    body = payload("native")
                    expected = receipt(save(client, body), body)
                    assert receipt(read(client, body), body) == expected
            assert expected is not None
            after = snapshot(restored)
            exact_delta(before, after, expected, subjects["operator"])
            with TestClient(app_for(runtime)) as client:
                assert read(client, expected).json() == expected
                assert save(client, {key: expected[key] for key in
                    ("request_id", "name", "hostname", "region", "role")}).status_code == 409
                assert read(client, expected, "foreign", other_target).status_code == 404
                assert read(client, expected, "member").status_code == 403
            assert snapshot(restored) == after and snapshot(source) == original
            assert not provider_calls
    print("Operations disabled inventory restricted restore, exact audit/row reconciliation, "
          "one-winner race, rollback and no provider calls:",
          "security enabled" if secured else "local login",
          "compiled browser" if browser else "native HTTP", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--http-only", action="store_true")
    args = parser.parse_args()
    exercise(secured=True)
    exercise(browser=not args.http_only)
