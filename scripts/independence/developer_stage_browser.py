"""Isolated disabled client staging, lost reply, fresh recovery and restore.

Only synthetic accounts, explicitly simulated entitlements, local sessions and
disposable PostgreSQL. No credential issuance, webhook or provider delivery.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from secrets import token_hex, token_urlsafe
from threading import Barrier, Event
from time import time
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from httpx import Client
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker
from ithute_developer import create_app
from ithute_developer import storage as m
from ithute_developer.service import Developer, Entitlement
from ithute_developer.staged_registration import _audit_action
from ithute_shared.licensing import ProductLicenses, Subscription
from .fixture_login import configured_fixture_login
from ithute_shared.login import initialize as initialize_login

from .browser_controls import (
    enter_field, reply, require_visible_review, run_local, sign_in, sign_out,
    track_compiled_fonts, verify_compiled_fonts,
)
from .developer_stage_delta import stage_delta
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot

PRODUCT = "developer"
ROOT = "/api/v1/" + PRODUCT
BUILD = Path(__file__).resolve().parents[2] / "products/developer/frontend/build/web"
STAGING = {"client_id": "fixture.stage", "name": "Synthetic stage", "scopes": ["mail.read"]}


@contextmanager
def restricted(restored):
    secret = token_hex(32)
    role = "developer_fixture_operator"
    with restored.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{secret}'")
        db.exec_driver_sql("REVOKE CONNECT ON DATABASE developer_stage_source, developer_stage_auth FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE developer_stage_restore TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA developer TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA developer TO {role}")
        db.exec_driver_sql(f"GRANT INSERT ON developer.clients, developer.audit TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (tenant_id) ON developer.accounts TO {role}")
    runtime = create_engine(restored.url.set(username=role, password=secret), hide_parameters=True)
    try:
        with runtime.connect() as db:
            assert db.scalar(text("SELECT current_user")) == role
            assert db.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user")) is False
            for table in ("clients", "audit", "api_keys", "webhooks", "access_requests"):
                for op in ("UPDATE", "DELETE", "TRUNCATE"):
                    assert db.scalar(text("SELECT has_table_privilege(current_user, :t, :op)"),
                                     {"t": "developer." + table, "op": op}) is False
                if table not in ("clients", "audit"):
                    assert db.scalar(text("SELECT has_table_privilege(current_user, :t, 'INSERT')"),
                                     {"t": "developer." + table}) is False
            for name in ("developer_stage_source", "developer_stage_auth"):
                assert db.scalar(text("SELECT has_database_privilege(current_user, :name, 'CONNECT')"),
                                 {"name": name}) is False
            assert db.scalar(text("SELECT has_schema_privilege(current_user, 'developer', 'CREATE')")) is False
        yield runtime
    finally:
        runtime.dispose()


def refs(review):
    return {k: review[k] for k in ("request_id", "client_id")}


@contextmanager
def fixture(source, restored, auth, pg, *, browser):
    tenant, other = uuid4(), uuid4()
    m.initialize(source)
    initialize_login(auth, PRODUCT)
    login = configured_fixture_login(PRODUCT, auth)
    admin = ["platform.owner", "developer.step_up", "developer.read"]
    stage = [*admin, "developer.clients"]
    identities = {
        "operator": (tenant, uuid4(), stage),
        "observer": (tenant, uuid4(), stage),
        "reviewer": (tenant, uuid4(), [*admin, "developer.review"]),
        "applicant": (tenant, uuid4(), ["developer.read", "developer.request"]),
        "selfowner": (tenant, uuid4(), [*stage, "developer.request"]),
        "reader": (tenant, uuid4(), ["developer.read"]),
        "manager": (tenant, uuid4(), ["platform.owner", "developer.step_up", "developer.clients"]),
        "low": (tenant, uuid4(), ["platform.owner", "developer.clients", "developer.read"]),
        "foreign": (other, uuid4(), [*stage, "developer.review"]),
        "foreignapplicant": (other, uuid4(), ["developer.read", "developer.request"]),
    }
    passwords = {label: token_urlsafe(24) for label in identities}
    for label, (org, actor, permissions) in identities.items():
        login.provision(str(org), str(actor), label, permissions, password=passwords[label])
    with source.begin() as db:
        db.execute(m.Account.__table__.insert(), [{"tenant_id": org} for org in (tenant, other)])
    grants = {(identities[label][0], identities[label][1], "email"): Entitlement(
        identities[label][0], identities[label][1], "email", True, True,
        frozenset({"mail.read", "events:mail.received"}), 1,
    ) for label in ("applicant", "foreignapplicant", "selfowner")}
    unavailable = Event()
    calls = []
    committed = []

    def policy(org, actor, product):
        calls.append((org, actor, product))
        if unavailable.is_set():
            raise OSError("Synthetic entitlement unavailable")
        return grants.get((org, actor, product))

    def disconnected(*args, **kwargs):
        raise AssertionError("Unexpected provider reference")

    def app(engine, *, lose=False, expired=False):
        instance = create_app(verify=login, service=Developer(sessionmaker(engine), policy, disconnected))
        ProductLicenses(
            PRODUCT, {"fixture": {PRODUCT: ["read", "request", "review", "stage"]}},
            [Subscription(str(org), "fixture", "active", 0, 2 if expired else int(time()) + 900)
             for org in (tenant, other)],
            required={"developer.read": "read", "developer.request": "request",
                      "developer.review": "review", "developer.clients": "stage"},
        ).install(instance)
        if lose:
            @instance.middleware("http")
            async def lose_response(request, call_next):
                response = await call_next(request)
                if (request.method == "POST" and request.url.path == path
                        and response.status_code == 200):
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
    path = scope + "/clients/staged-registrations"
    receipt_path = path + "/receipt"
    foreign_path = foreign_scope + "/clients/staged-registrations"

    def approved(origin, applicant, reviewer, base):
        with acting(origin, applicant) as client:
            result = client.post(base + "/requests", json={
                "product": "email", "justification": "Synthetic scoped developer staging",
            })
            assert result.status_code == 201
            request_id = result.json()["id"]
        with acting(origin, reviewer) as client:
            assert client.post(base + f"/requests/{request_id}/decision", json={"decision": "approved"}).status_code == 200
        org, owner, _ = identities[applicant]
        return {"request_id": request_id, "tenant_id": str(org), "owner_user_id": str(owner),
                "requested_product": "email"}

    with _loopback(app(source)) as origin:
        intent = {**approved(origin, "applicant", "reviewer", scope), **STAGING}
        self_intent = {**approved(origin, "selfowner", "reviewer", scope), **STAGING}
        foreign_intent = {**approved(origin, "foreignapplicant", "foreign", foreign_scope), **STAGING}
        with acting(origin, "operator") as client:
            for legacy in ("legacy.active", "legacy.disabled"):
                result = client.post(scope + "/clients/registration", json={**intent, "client_id": legacy})
                assert result.status_code == 200
                if legacy == "legacy.disabled":
                    assert client.delete(scope + "/clients/" + result.json()["id"]).status_code == 204
        with acting(origin, "foreign") as client:
            result = client.post(foreign_path, json=foreign_intent)
            assert result.status_code == 200 and result.json()["active"] is False
            foreign_receipt = result.json()
    pg("pg_dump", "-Fc", "--schema=developer", "-f", "developer-stage.dump", "developer_stage_source")
    pg("pg_restore", "-e", "-1", "-d", "developer_stage_restore", "developer-stage.dump")
    original = snapshot(source)
    assert snapshot(restored) == original
    with restricted(restored) as runtime:
        before_calls = len(calls)
        with _loopback(app(runtime, expired=True)) as origin:
            with acting(origin, "operator") as client:
                assert client.post(path, json=intent).status_code == 403
                assert client.get(receipt_path, params=refs(intent)).status_code == 403
        assert len(calls) == before_calls and snapshot(restored) == original
        # Independent race/rollback acceptance, using real role-limited SQL.
        with _loopback(app(runtime)) as origin:
            for label in ("reader", "manager", "low", "reviewer", "applicant", "foreign"):
                with acting(origin, label) as client:
                    assert client.post(path, json=intent).status_code == 403
                    assert client.get(receipt_path, params=refs(intent)).status_code == 403
            with acting(origin, "selfowner") as client:
                assert client.post(path, json=self_intent).status_code == 403
            with acting(origin, "operator") as client:
                assert client.get(receipt_path, params=refs(intent)).status_code == 404
                for legacy in ("legacy.active", "legacy.disabled"):
                    assert client.get(receipt_path, params={**refs(intent), "client_id": legacy}).status_code == 404
                    assert client.post(path, json={**intent, "client_id": legacy}).status_code == 409
                assert client.post(path, json={**intent, "scopes": ["mail.write"]}).status_code == 403
                assert client.post(path, json={**intent, "owner_user_id": str(uuid4())}).status_code == 409
                unavailable.set()
                assert client.post(path, json=intent).status_code == 503
                unavailable.clear()
            assert snapshot(restored) == original
            with restored.begin() as db:
                db.exec_driver_sql("ALTER TABLE developer.audit ADD CONSTRAINT fixture_reject_stage "
                                   f"CHECK (left(action, length('client.stage.')) <> 'client.stage.' OR tenant_id <> '{tenant}'::uuid)")
            try:
                with acting(origin, "operator") as client:
                    assert client.post(path, json=intent).status_code == 409
                    assert client.get(receipt_path, params=refs(intent)).status_code == 404
                assert snapshot(restored) == original
            finally:
                with restored.begin() as db:
                    db.exec_driver_sql("ALTER TABLE developer.audit DROP CONSTRAINT fixture_reject_stage")
            raced = {**intent, "client_id": "fixture.race"}
            gate = Barrier(2, timeout=10)

            def attempt():
                with acting(origin, "operator") as client:
                    gate.wait()
                    result = client.post(path, json=raced)
                    assert result.status_code == 200
                    return result.json()

            with ThreadPoolExecutor(max_workers=2) as pool:
                first, second = pool.submit(attempt), pool.submit(attempt)
                race_receipt = first.result()
                assert race_receipt == second.result()
            with acting(origin, "operator") as client:
                assert client.post(path, json={**raced, "name": "Conflicting race"}).status_code == 409

        def expected_event(receipt):
            with sessionmaker(restored)() as db:
                row = db.get(m.Client, UUID(receipt["id"]))
                request = db.get(m.Request, UUID(receipt["request_id"]))
                assert row.active is False
                return receipt, str(identities["operator"][1]), _audit_action(request, row)

        baseline = snapshot(restored)
        race_record = expected_event(race_receipt)
        assert stage_delta(original, baseline, [race_record]) == 1
        instance = app(runtime, lose=True)
        if browser:
            verify_compiled_fonts(BUILD)
            instance.mount("/", StaticFiles(directory=BUILD, html=True))

        with _loopback(instance) as origin:
            def verify(receipt):
                assert committed == [200] and unavailable.is_set()
                assert receipt == {**intent, "id": receipt["id"], "active": False, "credential_issued": False}
                saved = snapshot(restored)
                call_count = len(calls)
                with acting(origin, "operator") as client:
                    result = client.get(receipt_path, params=refs(intent))
                    assert result.status_code == 200 and result.json() == receipt
                    assert "no-store" in result.headers["cache-control"]
                    assert client.get(receipt_path, params={**refs(intent), "request_id": str(uuid4())}).status_code == 404
                with acting(origin, "observer") as client:
                    assert client.get(receipt_path, params=refs(intent)).status_code == 404
                    assert client.post(path, json=intent).status_code == 409
                with acting(origin, "foreign") as client:
                    assert client.get(receipt_path, params=refs(intent)).status_code == 403
                    assert client.get(foreign_path + "/receipt", params=refs(intent)).status_code == 404
                    result = client.get(foreign_path + "/receipt", params=refs(foreign_intent))
                    assert result.status_code == 200 and result.json() == foreign_receipt
                record = expected_event(receipt)
                assert stage_delta(baseline, saved, [record]) == 1
                assert stage_delta(original, saved, [race_record, record]) == 2
                assert snapshot(source) == original and snapshot(restored) == saved
                assert len(calls) == call_count
            yield origin, str(tenant), passwords["operator"], login, intent, verify, acting


def exercise(page, origin, tenant, password, login, intent, verify, acting):
    path = f"{ROOT}/tenants/{tenant}/clients/staged-registrations"
    page.set_viewport_size({"width": 360, "height": 1900})
    fonts_loaded = track_compiled_fonts(page, origin)
    token = sign_in(page, origin, ROOT, tenant, password, login)
    fonts_loaded()
    button = lambda name: page.get_by_role("button", name=name, exact=True)
    fields = page.locator("flt-semantics input, flt-semantics textarea")

    def query_response(endpoint, values):
        def matches(response):
            uri = urlsplit(response.url)
            return (response.url.startswith(origin + "/") and uri.path == endpoint
                    and response.request.method == "GET"
                    and parse_qs(uri.query) == {key: [value] for key, value in values.items()})
        return matches

    button("Check approval for staging").wait_for()
    for index, value in enumerate((intent["request_id"], intent["client_id"])):
        enter_field(page, fields.nth(index), value, obscured=False)
    with page.expect_response(query_response(f"{ROOT}/tenants/{tenant}/clients/approval",
                                             {"request_id": intent["request_id"]})) as approval:
        button("Check approval for staging").click()
    assert approval.value.status == 200
    assert {k: approval.value.json()[k] for k in ("request_id", "tenant_id", "owner_user_id", "requested_product")} == {
        k: intent[k] for k in ("request_id", "tenant_id", "owner_user_id", "requested_product")}
    button("Review disabled client").wait_for()
    enter_field(page, fields.nth(1), intent["name"], obscured=False)
    page.get_by_role("checkbox", name="mail.read", exact=True).click()
    exact = query_response(path + "/receipt", refs(intent))
    with page.expect_response(exact) as absent:
        button("Review disabled client").click()
    assert absent.value.status == 404
    require_visible_review(page, button("Confirm disabled staging"), (
        "Check disabled client details", "fixture.stage · email · mail.read", "Name · Synthetic stage",
    ))
    with reply(page, origin, path, "POST") as saved:
        button("Confirm disabled staging").click()
    assert saved.value.status == 503 and saved.value.request.post_data_json == intent
    button("Check staged client receipt").wait_for()
    assert not button("Confirm disabled staging").count()
    with page.expect_response(exact) as checked:
        button("Check staged client receipt").click()
    assert checked.value.status == 200
    receipt = checked.value.json()
    require_visible_review(page, button("Clear staged receipt"), (
        "Check staged client receipt", "Staged client receipt: fixture.stage · email · mail.read", "Name · Synthetic stage",
    ))
    sign_out(page, origin, ROOT, token, login)
    token = sign_in(page, origin, ROOT, tenant, password, login)
    fonts_loaded()
    button("Find staged client receipt").wait_for()
    for index, value in enumerate((intent["request_id"], intent["client_id"])):
        enter_field(page, fields.nth(index), value, obscured=False)
    with page.expect_response(exact) as found:
        button("Find staged client receipt").click()
    assert found.value.status == 200 and found.value.json() == receipt
    require_visible_review(page, button("Clear staged receipt"), (
        "Check staged client receipt", "Staged client receipt: fixture.stage · email · mail.read", "Name · Synthetic stage",
    ))
    sign_out(page, origin, ROOT, token, login)
    fonts_loaded()
    verify(receipt)


def http_only(origin, tenant, password, login, intent, verify, acting):
    path = f"{ROOT}/tenants/{tenant}/clients/staged-registrations"
    with acting(origin, "operator") as client:
        assert client.post(path, json=intent).status_code == 503
        result = client.get(path + "/receipt", params=refs(intent))
        assert result.status_code == 200
    verify(result.json())


def run(browser=True):
    with disposable() as (fresh, pg):
        engines = [fresh("developer_stage_" + name) for name in ("source", "restore", "auth")]
        try:
            with fixture(*engines, pg, browser=browser) as args:
                if browser:
                    run_local(ROOT, args, exercise, [200, 503, 200, 200, 200])
                else:
                    http_only(*args)
        finally:
            for engine in engines:
                engine.dispose()
    print("Developer disabled staging, exact recovery, restored append-only history and isolated races passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--http-only", action="store_true")
    run(not parser.parse_args().http_only)
