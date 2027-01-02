"""Local source binding, reviewed registration and recovery on restored synthetic data.

No remote hardware, actual telemetry, command execution or provider communication.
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
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from ithute_hardware import create_app, storage as m
from ithute_hardware.service import Binding, Hardware, VerifiedReading
from ithute_shared.licensing import ProductLicenses, Subscription
from .fixture_login import configured_fixture_login
from ithute_shared.login import initialize as initialize_login

from .browser_controls import (enter_field, reply, require_visible_review, run_local,
                               sign_in, sign_out, track_compiled_fonts, verify_compiled_fonts)
from .hardware_registration_delta import registration_delta
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot

ROOT = "/api/v1/hardware"
BUILD = Path(__file__).resolve().parents[2] / "products/hardware/frontend/build/web"
TAG = "LAB-NEW"
NAME = "Reviewed station"


@contextmanager
def restricted(restored):
    # All identifiers are fixed fixture names; credentials are freshly generated
    # and never printed. The cluster and three DBs exist only inside disposable().
    role, secret = "hardware_fixture_registration", token_hex(32)
    with restored.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{secret}'")
        db.exec_driver_sql("REVOKE CONNECT ON DATABASE hardware_registration_source, hardware_registration_auth FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE hardware_registration_restore TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA hardware TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA hardware TO {role}")
        db.exec_driver_sql(f"GRANT INSERT ON hardware.equipment, hardware.audit TO {role}")
        # The account row lock requires column UPDATE, not authority over history.
        db.exec_driver_sql(f"GRANT UPDATE (tenant_id) ON hardware.accounts TO {role}")
    runtime = create_engine(restored.url.set(username=role, password=secret), hide_parameters=True)
    try:
        with runtime.connect() as db:
            assert db.scalar(text("SELECT current_user")) == role
            assert db.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user")) is False
            assert not db.scalar(text("SELECT has_schema_privilege(current_user, 'hardware', 'CREATE')"))
            for database in ("hardware_registration_source", "hardware_registration_auth"):
                assert not db.scalar(text("SELECT has_database_privilege(current_user, :database, 'CONNECT')"),
                                     {"database": database})
            for table in ("equipment", "audit", "readings", "incidents"):
                for privilege in ("UPDATE", "DELETE", "TRUNCATE"):
                    assert not db.scalar(text("SELECT has_table_privilege(current_user, :table, :privilege)"),
                                         {"table": "hardware." + table, "privilege": privilege})
        with runtime.begin() as db:
            for statement in ("UPDATE hardware.equipment SET name=name WHERE false",
                              "DELETE FROM hardware.audit WHERE false",
                              "DELETE FROM hardware.readings WHERE false",
                              "DELETE FROM hardware.incidents WHERE false"):
                try:
                    with db.begin_nested():
                        db.exec_driver_sql(statement)
                except DBAPIError as exc:
                    assert exc.orig.sqlstate == "42501"
                else:
                    raise AssertionError("Unexpected history mutation privilege")
        yield runtime
    finally:
        runtime.dispose()


@contextmanager
def fixture(source, restored, auth, pg, *, browser):
    tenant, other, owner, alternate, foreign, server, legacy_server, retired_server, race_server, rejected_server = (
        uuid4() for _ in range(10))
    m.initialize(source)
    initialize_login(auth, "hardware")
    login = configured_fixture_login("hardware", auth)
    rights = ["platform.owner", "hardware.read", "hardware.manage"]
    identities = {
        "operator": (tenant, owner, [*rights, "hardware.collect"]),
        "alternate": (tenant, alternate, rights),
        "foreign": (other, foreign, rights),
        "reader": (tenant, uuid4(), rights[:2]),
        "manager": (tenant, uuid4(), ["platform.owner", "hardware.manage"]),
        "nonowner": (tenant, uuid4(), rights[1:]),
    }
    passwords = {name: token_urlsafe(24) for name in identities}
    for label, (org, actor, permissions) in identities.items():
        login.provision(str(org), str(actor), label, permissions, password=passwords[label])
    with source.begin() as db:
        db.execute(m.Account.__table__.insert(), [{"tenant_id": org} for org in (tenant, other)])
    directory = {
        (tenant, server): NAME,
        (tenant, legacy_server): "Existing station",
        (tenant, retired_server): "Retired station",
        (tenant, rejected_server): "Rollback station",
        (other, race_server): "Foreign station",
    }
    calls = []
    unavailable = Event()
    committed = []

    def lookup(org, node):
        calls.append((org, node))
        if unavailable.is_set():
            raise OSError("Synthetic directory unavailable")
        name = directory.get((org, node))
        return Binding(org, node, name) if name else None

    def no_observation(*args):
        raise AssertionError("Unexpected hardware observation")

    def source_observation(org, node):
        assert (org, node) == (tenant, legacy_server)
        return VerifiedReading(org, node, str(node), uuid4().hex, int(time()) - 60, {
            "schema_version": 1, "thermal": {"zones_seen": 1, "max_celsius": 91},
            "memory": {"total_kb": 100, "available_kb": 40},
        })

    path = f"{ROOT}/tenants/{tenant}/registration-review"
    foreign_path = f"{ROOT}/tenants/{other}/registration-review"
    query = {"server_id": str(server), "tag": TAG}

    def app(engine, *, lose=False, expired=False, source_sample=False):
        instance = create_app(verify=login, service=Hardware(
            sessionmaker(engine), lookup, source_observation if source_sample else no_observation))
        ProductLicenses("hardware", {"fixture": {"hardware": ["view", "manage"]}},
            [Subscription(str(org), "fixture", "active", 0, 2 if expired else int(time()) + 900)
             for org in (tenant, other)],
            required={"hardware.read": "view", "hardware.manage": "manage", "hardware.collect": "manage"}).install(instance)
        if lose:
            @instance.middleware("http")
            async def lost(request, call_next):
                response = await call_next(request)
                if request.method == "POST" and request.url.path == path and response.status_code == 200:
                    committed.append(response.status_code)
                    unavailable.set()
                    return JSONResponse({"detail": "Synthetic unavailable reply"}, status_code=503)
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

    with _loopback(app(source, source_sample=True)) as origin:
        with acting(origin, "operator") as client:
            prefix = f"{ROOT}/tenants/{tenant}/equipment"
            old = client.post(prefix, json={"server_id": str(legacy_server), "tag": "OLD"})
            retired = client.post(prefix, json={"server_id": str(retired_server), "tag": "RETIRED"})
            assert old.status_code == retired.status_code == 201
            # Preserve genuine product-generated synthetic reading, incident and audit
            # rows from the pre-restore source, not just empty history tables.
            old_path = prefix + "/" + old.json()["id"]
            assert client.post(old_path + "/collect").status_code == 200
            detail = client.get(old_path).json()
            assert len(detail["readings"]) == len(detail["incidents"]) == 1
            assert client.post(prefix + "/" + retired.json()["id"] + "/retire").status_code == 200
            assert client.get(path + "/receipt", params={"server_id": str(legacy_server), "tag": "OLD"}).status_code == 404
    pg("pg_dump", "-Fc", "--schema=hardware", "-f", "hardware-registration.dump", "hardware_registration_source")
    pg("pg_restore", "-e", "-1", "-d", "hardware_registration_restore", "hardware-registration.dump")
    original = snapshot(source)
    assert snapshot(restored) == original

    with restricted(restored) as runtime:
        before_calls = len(calls)
        with _loopback(app(runtime, expired=True)) as origin:
            with acting(origin, "operator") as client:
                assert client.get(path, params=query).status_code == 403
                assert client.get(path + "/receipt", params=query).status_code == 403
        assert len(calls) == before_calls and snapshot(restored) == original

        instance = app(runtime, lose=True)
        if browser:
            verify_compiled_fonts(BUILD)
            instance.mount("/", StaticFiles(directory=BUILD, html=True))
        with _loopback(instance) as origin:
            with acting(origin, "operator") as client:
                preview = client.get(path, params=query)
                assert preview.status_code == 200
                reviewed = preview.json()
                assert reviewed["name"] == NAME and reviewed["tag"] == TAG
                assert UUID(reviewed["equipment_id"]).version == 5
                assert client.get(path + "/receipt", params=query).status_code == 404
                assert client.get(path, params=query | {"tag": "OLD"}).status_code == 409
                assert client.get(path, params=query | {"server_id": str(legacy_server)}).status_code == 409
                directory[(tenant, server)] = "Changed source"
                assert client.post(path, json=reviewed).status_code == 409
                directory[(tenant, server)] = NAME
                unavailable.set()
                assert client.post(path, json=reviewed).status_code == 503
                assert client.get(path + "/receipt", params=query).status_code == 404
                unavailable.clear()
                assert client.post(path, json=reviewed | {"equipment_id": str(uuid4())}).status_code == 409
                assert client.post(path, json=reviewed | {"tenant_id": str(other)}).status_code == 403
                rejection_query = {"server_id": str(rejected_server), "tag": "ROLLBACK"}
                rejected = client.get(path, params=rejection_query).json()
                rejected_id = UUID(rejected["equipment_id"])
                # Reject only this new fixture event; all valid historical
                # registration and retirement audits remain in the restored DB.
                with restored.begin() as db:
                    db.exec_driver_sql(
                        "ALTER TABLE hardware.audit ADD CONSTRAINT fixture_reject_registration "
                        f"CHECK (action <> 'register' OR reference <> '{rejected_id}'::uuid)")
                try:
                    assert client.post(path, json=rejected).status_code == 409
                    assert client.get(path + "/receipt", params=rejection_query).status_code == 404
                    assert snapshot(restored) == original
                finally:
                    with restored.begin() as db:
                        db.exec_driver_sql("ALTER TABLE hardware.audit DROP CONSTRAINT fixture_reject_registration")

            for label in ("reader", "manager", "nonowner", "foreign"):
                with acting(origin, label) as client:
                    assert client.post(path, json=reviewed).status_code == 403
            for label in ("manager", "nonowner", "foreign"):
                with acting(origin, label) as client:
                    assert client.get(path + "/receipt", params=query).status_code == 403
            assert snapshot(restored) == original and committed == []

            raced_query = {"server_id": str(race_server), "tag": TAG}
            with acting(origin, "foreign") as client:
                raced = client.get(foreign_path, params=raced_query).json()
                assert raced["tenant_id"] == str(other) and raced["name"] == "Foreign station"
            gate = Barrier(2, timeout=10)

            def attempt():
                with acting(origin, "foreign") as client:
                    gate.wait()
                    result = client.post(foreign_path, json=raced)
                    assert result.status_code == 200
                    return result.json()

            with ThreadPoolExecutor(max_workers=2) as pool:
                first, second = pool.submit(attempt), pool.submit(attempt)
                assert first.result() == second.result()
                foreign_receipt = first.result()
            baseline = snapshot(restored)
            assert registration_delta(original, baseline, 1) == 1
            assert snapshot(source) == original

            def verify(review, receipt):
                assert review == reviewed
                assert committed == [200] and unavailable.is_set()
                assert {k: receipt[k] for k in reviewed} == reviewed
                assert receipt["registered"] is True and UUID(receipt["audit_id"]).int
                saved = snapshot(restored)
                count = len(calls)
                with acting(origin, "operator") as client:
                    response = client.get(path + "/receipt", params=query)
                    assert response.status_code == 200 and response.json() == receipt
                    assert "no-store" in response.headers["cache-control"]
                    assert client.get(path + "/receipt", params=query | {"tag": "OTHER"}).status_code == 404
                    assert client.get(path + "/receipt", params={"server_id": str(legacy_server), "tag": "OLD"}).status_code == 404
                with acting(origin, "alternate") as client:
                    assert client.get(path + "/receipt", params=query).status_code == 404
                    assert client.post(path, json=review).status_code == 409
                with acting(origin, "foreign") as client:
                    assert client.get(path + "/receipt", params=query).status_code == 403
                    assert client.get(foreign_path + "/receipt", params=query).status_code == 404
                    assert client.get(foreign_path + "/receipt", params=raced_query).json() == foreign_receipt
                    # Exact same actor receipt is replayed even if source is unavailable.
                    assert client.post(foreign_path, json=raced).json() == foreign_receipt
                with sessionmaker(restored)() as db:
                    row = db.get(m.Equipment, UUID(review["equipment_id"]))
                    assert (row.tenant_id, row.server_id, row.tag, row.name) == (tenant, server, TAG, NAME)
                    assert not row.retired and row.last_seen is None and row.maintenance_until is None
                    event = db.scalars(select(m.Audit).where(m.Audit.equipment_id == row.id)).one()
                    assert (event.actor, event.action, event.reference, str(event.id)) == (
                        owner, "register", row.id, receipt["audit_id"])
                assert len(calls) == count
                assert snapshot(source) == original and snapshot(restored) == saved
                assert registration_delta(baseline, saved, 1) == 1
                assert registration_delta(original, saved, 2) == 2

            yield origin, str(tenant), passwords["operator"], login, reviewed, verify, acting


def exercise(page, origin, tenant, password, login, reviewed, verify, acting):
    path = f"{ROOT}/tenants/{tenant}/registration-review"
    query = {"server_id": reviewed["server_id"], "tag": reviewed["tag"]}
    page.set_viewport_size({"width": 360, "height": 1900})
    fonts_loaded = track_compiled_fonts(page, origin)
    button = lambda label: page.get_by_role("button", name=label, exact=True)
    fields = page.locator("flt-semantics input, flt-semantics textarea")

    def enter():
        button("Review equipment registration").wait_for()
        # Existing three independent editors each have one empty tag before
        # registration. The actual query and exact submitted payload are checked.
        enter_field(page, fields.nth(3), query["server_id"], obscured=False)
        enter_field(page, fields.nth(4), TAG, obscured=False)

    def exact(method, resource):
        def match(response):
            uri = urlsplit(response.url)
            return (response.url.startswith(origin + "/") and uri.path == path + resource
                    and response.request.method == method
                    and parse_qs(uri.query) == {k: [v] for k, v in query.items()})
        return match

    token = sign_in(page, origin, ROOT, tenant, password, login)
    fonts_loaded()
    enter()
    with page.expect_response(exact("GET", "")) as preview:
        button("Review equipment registration").click()
    assert preview.value.status == 200 and preview.value.json() == reviewed
    require_visible_review(page, button("Confirm equipment registration"),
                           ("Review registration details", NAME + " · " + TAG))
    with reply(page, origin, path, "POST") as confirmed:
        button("Confirm equipment registration").click()
    assert confirmed.value.status == 503
    assert confirmed.value.request.post_data_json == reviewed
    button("Confirm equipment registration").wait_for(state="hidden")
    with page.expect_response(exact("GET", "/receipt")) as checked:
        button("Check registration receipt").click()
    assert checked.value.status == 200
    receipt = checked.value.json()
    require_visible_review(page, button("Check registration receipt"),
                           ("Stored registration for " + TAG + ".", NAME + " · " + TAG))
    sign_out(page, origin, ROOT, token, login)
    assert not button("Check registration receipt").count()
    token = sign_in(page, origin, ROOT, tenant, password, login)
    enter()
    with page.expect_response(exact("GET", "/receipt")) as found:
        button("Check registration receipt").click()
    assert found.value.status == 200 and found.value.json() == receipt
    require_visible_review(page, button("Check registration receipt"),
                           ("Stored registration for " + TAG + ".", NAME + " · " + TAG))
    assert not button("Confirm equipment registration").count()
    sign_out(page, origin, ROOT, token, login)
    fonts_loaded()
    verify(reviewed, receipt)


def http_only(origin, tenant, password, login, reviewed, verify, acting):
    path = f"{ROOT}/tenants/{tenant}/registration-review"
    with acting(origin, "operator") as client:
        assert client.post(path, json=reviewed).status_code == 503
        response = client.get(path + "/receipt", params={
            "server_id": reviewed["server_id"], "tag": reviewed["tag"]})
        assert response.status_code == 200
    verify(reviewed, response.json())


def run(browser=True):
    with disposable() as (fresh, pg):
        engines = [fresh("hardware_registration_" + n) for n in ("source", "restore", "auth")]
        try:
            with fixture(*engines, pg, browser=browser) as args:
                if browser:
                    run_local(ROOT, args, exercise, [200, 503, 200, 200, 200])
                else:
                    http_only(*args)
        finally:
            for engine in engines:
                engine.dispose()
    print("Hardware reviewed registration, exact receipt, append-only restoration and operator isolation passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--http-only", action="store_true")
    if not __debug__:
        raise RuntimeError("Assertions required")
    run(not parser.parse_args().http_only)
