"""Review, reserve and recover once in a disposable restored Hosting store.

Only synthetic local metadata is queued. No worker, real provisioning,
transport, public hostname, credential export or production connection.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from secrets import token_urlsafe
from threading import Barrier, Event
from time import time
from urllib.parse import urlsplit, parse_qs
from uuid import uuid4

from cryptography.fernet import Fernet
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from httpx import Client
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from ithute_hosting import create_app
from ithute_hosting.service import Hosting, Package, Placement
from ithute_hosting.storage import Account, Audit, HostingDatabase, initialize
from ithute_shared.licensing import ProductLicenses, Subscription
from .fixture_login import configured_fixture_login
from ithute_shared.login import initialize as initialize_login

from .browser_controls import (
    enter_field, reply, require_visible_review, run_local, sign_in, sign_out,
    track_compiled_fonts, verify_compiled_fonts,
)
from .measure_tenant_sessions import _loopback
from .hosting_reservation_delta import reservation_delta
from .rehearse import disposable, snapshot

PRODUCT = "hosting"
ROOT = "/api/v1/" + PRODUCT
BUILD = Path(__file__).resolve().parents[2] / "products/hosting/frontend/build/web"
INTENT = {"name": "reviewed", "engine": "postgresql", "storage_mb": 512, "project_id": None}
QUERY = {key: str(value) for key, value in INTENT.items() if value is not None}


@contextmanager
def fixture(source, restored, auth, pg, *, browser):
    tenant, other, owner, observer, foreign, node, other_node = (uuid4() for _ in range(7))
    initialize(source)
    initialize_login(auth, PRODUCT)
    login = configured_fixture_login(PRODUCT, auth)
    actors = (
        (tenant, owner, "operator", ["hosting.read", "hosting.manage"]),
        (tenant, observer, "observer", ["hosting.read", "hosting.manage"]),
        (other, foreign, "foreign", ["hosting.read", "hosting.manage"]),
        (tenant, uuid4(), "reader", ["hosting.read"]),
        (tenant, uuid4(), "manager", ["hosting.manage"]),
    )
    secrets = {label: token_urlsafe(24) for _, _, label, _ in actors}
    for org, actor, label, permissions in actors:
        login.provision(str(org), str(actor), label, permissions,
                        password=secrets[label])
    with source.begin() as db:
        db.execute(Account.__table__.insert(), [{"tenant_id": x} for x in (tenant, other)])

    def quota(org):
        return Package(org, uuid4(), "local", "Local", True,
                       1024, 1000, 512, 3, 4096, 3, 4096, 4096)

    plans = {org: quota(org) for org in (tenant, other)}
    nodes = {tenant: node, other: other_node}
    provider_calls = []
    outage = Event()
    placement_down = Event()
    committed_replies = []
    codec = Fernet(Fernet.generate_key())

    def plan(org):
        provider_calls.append(("plan", org))
        if outage.is_set():
            raise OSError("Synthetic plan unavailable")
        return plans[org]

    def place(*, tenant_id, **kwargs):
        provider_calls.append(("placement", tenant_id))
        if outage.is_set() or placement_down.is_set():
            raise OSError("Synthetic placement unavailable")
        return Placement(tenant_id, nodes[tenant_id], "local", 1)

    def encrypt(value):
        assert not outage.is_set()
        return codec.encrypt(value.encode()).decode()

    def unused(*args, **kwargs):
        raise AssertionError("Unrelated adapter invoked")

    def app(engine, *, lose=False, expired=False):
        instance = create_app(verify=login, service=Hosting(
            sessionmaker(engine), plan, unused, place, encrypt,
        ))
        ProductLicenses(
            PRODUCT, {"local": {PRODUCT: ["reserve"]}},
            [Subscription(str(org), "local", "active", 0, 2 if expired else int(time()) + 900)
             for org in (tenant, other)],
            required={"hosting.read": "reserve", "hosting.manage": "reserve"},
        ).install(instance)
        if lose:
            @instance.middleware("http")
            async def lose_response(request, call_next):
                response = await call_next(request)
                if request.method == "POST" and request.url.path == (
                    f"{ROOT}/tenants/{tenant}/databases/reservations"
                ) and response.status_code == 200:
                    committed_replies.append(response.status_code)
                    outage.set()
                    return JSONResponse({"detail": "Synthetic unavailable reply"}, 503)
                return response
        return instance

    @contextmanager
    def acting(origin, label):
        org = other if label == "foreign" else tenant
        token = login.local(str(org), label, secrets[label])["token"]
        try:
            with Client(base_url=origin, trust_env=False, follow_redirects=False,
                        headers={"Authorization": "Bearer " + token}) as client:
                yield client
        finally:
            login.logout(token)
            assert login.resolve(token) is None

    # Preserve an existing other-tenant reservation with the same canonical name.
    with _loopback(app(source)) as origin:
        with acting(origin, "foreign") as client:
            response = client.post(f"{ROOT}/tenants/{other}/databases", json=INTENT)
            assert response.status_code == 201
    pg("pg_dump", "-Fc", "--schema=hosting", "-f", "hosting-reservations.dump",
       "hosting_reservation_source")
    pg("pg_restore", "-e", "-1", "-d", "hosting_reservation_restore",
       "hosting-reservations.dump")
    original = snapshot(source)
    assert snapshot(restored) == original
    def delta(before, after, additions):
        assert reservation_delta(
            before, after, additions,
            database_table=("hosting", HostingDatabase.__tablename__),
            audit_table=("hosting", Audit.__tablename__),
        ) == additions

    scope = f"{ROOT}/tenants/{tenant}"
    path = scope + "/databases/reservations"
    receipt_path = path + "/receipt"

    # Real licensing policy stays in the composition fixture, rather than a
    # product-internal import. Both exact endpoints must refuse the otherwise
    # permitted signed-in actor when the configured subscription is expired.
    before_calls = len(provider_calls)
    with _loopback(app(restored, expired=True)) as origin:
        with acting(origin, "operator") as client:
            assert client.post(path, json=INTENT).status_code == 403
            assert client.get(receipt_path, params=QUERY).status_code == 403
    assert len(provider_calls) == before_calls and snapshot(restored) == original

    instance = app(restored, lose=True)
    if browser:
        verify_compiled_fonts(BUILD)
        instance.mount("/", StaticFiles(directory=BUILD, html=True))
    with _loopback(instance) as origin:
        # An active real product licence does not grant either missing role.
        before_calls = len(provider_calls)
        for label in ("reader", "manager", "foreign"):
            with acting(origin, label) as client:
                assert client.post(path, json=INTENT).status_code == 403
                assert client.get(receipt_path, params=QUERY).status_code == 403
        assert len(provider_calls) == before_calls and snapshot(restored) == original

        # Before any attempted creation, demonstrate unavailable provider
        # does not leave a row or audit event.
        outage.set()
        with acting(origin, "operator") as client:
            assert client.get(receipt_path, params=QUERY).status_code == 404
            failed = client.post(path, json={**INTENT, "name": "unavailable"})
            assert failed.status_code == 503
        assert snapshot(restored) == original
        outage.clear()
        placement_down.set()
        with acting(origin, "operator") as client:
            assert client.post(path, json={**INTENT, "name": "unplaced"}).status_code == 503
        placement_down.clear()
        assert snapshot(restored) == original

        # Force a test-only late audit failure after candidate row flush, inside
        # the disposable target alone. The request transaction must roll back
        # both row and audit; remove the test constraint before proceeding.
        with restored.begin() as db:
            db.exec_driver_sql(
                "ALTER TABLE hosting.hosting_audit ADD CONSTRAINT fixture_reject_create "
                "CHECK (action <> 'hosting.database.create' OR tenant_id <> "
                f"'{tenant}'::uuid)"
            )
        try:
            with acting(origin, "operator") as client:
                assert client.post(path, json={**INTENT, "name": "rollback"}).status_code == 409
            assert snapshot(restored) == original
        finally:
            with restored.begin() as db:
                db.exec_driver_sql("ALTER TABLE hosting.hosting_audit DROP CONSTRAINT fixture_reject_create")
        assert snapshot(source) == original
        # Two actual signed-in sessions compete for a new name in the other
        # tenant. The tenant account lock and unique reservation identity
        # must leave one creation and audit, never two.
        gate = Barrier(2, timeout=10)
        foreign_path = f"{ROOT}/tenants/{other}/databases/reservations"

        def attempt():
            with acting(origin, "foreign") as client:
                gate.wait()
                return client.post(foreign_path, json={**INTENT, "name": "contended"}).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.submit(attempt), pool.submit(attempt)
            assert sorted([first.result(), second.result()]) == [200, 409]
        baseline = snapshot(restored)
        delta(original, baseline, 1)
        assert snapshot(source) == original

        def verify(receipt):
            assert committed_replies == [200] and outage.is_set()
            calls = len(provider_calls)
            saved = snapshot(restored)
            assert receipt["database_name"] == INTENT["name"]
            assert receipt["storage_mb"] == INTENT["storage_mb"]
            assert receipt["tenant_id"] == str(tenant) and receipt["node_id"] == str(node)
            assert receipt["status"] == "queued" and receipt["project_id"] is None
            assert "password" not in receipt and "username" not in receipt
            with acting(origin, "operator") as client:
                result = client.get(receipt_path, params=QUERY)
                assert result.status_code == 200 and result.json() == receipt
                assert "no-store" in result.headers["cache-control"]
                assert client.get(receipt_path, params={**QUERY, "storage_mb": 513}).status_code == 409
                usage = client.get(scope + "/usage").json()
                assert usage["hosting_database_count"] == 1
                assert usage["hosting_database_storage_bytes"] == 512 * 1024 * 1024
            with acting(origin, "observer") as client:
                assert client.get(receipt_path, params=QUERY).status_code == 404
            with acting(origin, "foreign") as client:
                assert client.get(receipt_path, params=QUERY).status_code == 403
                foreign_receipt = client.get(
                    f"{ROOT}/tenants/{other}/databases/reservations/receipt", params=QUERY
                )
                assert foreign_receipt.status_code == 200
                assert foreign_receipt.json()["id"] != receipt["id"]
            with sessionmaker(restored)() as db:
                rows = db.scalars(select(HostingDatabase)).all()
                events = db.scalars(select(Audit)).all()
                assert len(rows) == len(events) == 3
                row = next(r for r in rows if r.tenant_id == tenant)
                event = next(e for e in events if e.tenant_id == tenant)
                assert str(row.id) == receipt["id"] and row.status == "queued"
                assert row.claimed_at is None and row.completed_at is None and row.internal_host is None
                assert codec.decrypt(row.encrypted_password.encode())
                assert event.action == "hosting.database.create" and event.actor == owner
                assert event.resource_id == row.id
            assert snapshot(source) == original and snapshot(restored) == saved
            # Full exact delta: one new row and one audit; the original
            # and raced other-tenant history remain byte-identical.
            delta(baseline, saved, 1)
            delta(original, saved, 2)
            assert len(provider_calls) == calls

        yield origin, str(tenant), secrets["operator"], login, verify, acting


def exercise(page, origin, tenant, password, login, verify, acting):
    path = f"{ROOT}/tenants/{tenant}/databases/reservations"
    page.set_viewport_size({"width": 360, "height": 1200})
    fonts_loaded = track_compiled_fonts(page, origin)
    token = sign_in(page, origin, ROOT, tenant, password, login)
    fonts_loaded()

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    def receipt_response(r):
        uri = urlsplit(r.url)
        return (r.url.startswith(origin + "/") and uri.path == path + "/receipt"
                and r.request.method == "GET"
                and parse_qs(uri.query) == {key: [value] for key, value in QUERY.items()})

    button("Review new reservation").wait_for()
    fields = page.locator("flt-semantics input, flt-semantics textarea")
    # Cancellation is the first editor; the new name is the next field.
    enter_field(page, fields.nth(1), INTENT["name"], obscured=False)
    with page.expect_response(receipt_response) as preflight:
        button("Review new reservation").click()
    assert preflight.value.status == 404
    fonts_loaded()
    require_visible_review(page, button("Confirm new reservation"), (
        "Check reservation details", "reviewed · postgresql · 512 MB",
    ))
    with reply(page, origin, path, "POST") as saved:
        button("Confirm new reservation").click()
    assert saved.value.status == 503
    # Exact actual reviewed body, with no user-supplied node or credentials.
    assert saved.value.request.post_data_json == INTENT
    button("Check new reservation receipt").wait_for()
    assert not button("Confirm new reservation").count()
    with page.expect_response(receipt_response) as checked:
        button("Check new reservation receipt").click()
    assert checked.value.status == 200
    button("Clear reservation receipt").wait_for()
    require_visible_review(page, button("Clear reservation receipt"), (
        "Check reservation receipt", "Reservation receipt: reviewed · postgresql · 512 MB",
    ))
    fonts_loaded()
    assert not button("Show one-time credential").count()
    assert not button("Confirm new reservation").count()
    sign_out(page, origin, ROOT, token, login)
    assert not button("Review new reservation").count()
    verify(checked.value.json())


def http_only(origin, tenant, password, login, verify, acting):
    path = f"{ROOT}/tenants/{tenant}/databases/reservations"
    with acting(origin, "operator") as client:
        assert client.get(path + "/receipt", params=QUERY).status_code == 404
        assert client.post(path, json=INTENT).status_code == 503
        result = client.get(path + "/receipt", params=QUERY)
        assert result.status_code == 200
    verify(result.json())


def run(browser=True):
    with disposable() as (fresh, pg):
        engines = [fresh("hosting_reservation_" + n) for n in ("source", "restore", "auth")]
        try:
            with fixture(*engines, pg, browser=browser) as args:
                if browser:
                    run_local(ROOT, args, exercise, [200, 503, 200])
                else:
                    http_only(*args)
        finally:
            for engine in engines:
                engine.dispose()
    print("Hosting exact reviewed reservation, unavailable response, isolated restore and scope passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--http-only", action="store_true")
    run(not parser.parse_args().http_only)
