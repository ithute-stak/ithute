"""Recover a committed synthetic cancellation when its response is unavailable."""

import argparse
from contextlib import contextmanager
from pathlib import Path
from secrets import token_urlsafe
from threading import Event
from time import time
from uuid import uuid4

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

from .browser_controls import enter_field, reply, run_local, sign_in, sign_out
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot

PRODUCT = "hosting"
ROOT = "/api/v1/" + PRODUCT
BUILD = Path(__file__).resolve().parents[2] / "products/hosting/frontend/build/web"


@contextmanager
def fixture(source, restored, auth, pg, *, browser):
    tenant, owner, observer, node = (uuid4() for _ in range(4))
    initialize(source)
    initialize_login(auth, PRODUCT)
    login = configured_fixture_login(PRODUCT, auth)
    password, alternate = token_urlsafe(24), token_urlsafe(24)
    for actor, username, secret in (
        (owner, "operator", password),
        (observer, "observer", alternate),
    ):
        login.provision(
            str(tenant),
            str(actor),
            username,
            ["hosting.read", "hosting.manage"],
            password=secret,
        )
    with source.begin() as db:
        db.execute(Account.__table__.insert(), {"tenant_id": tenant})

    quota = Package(
        tenant, uuid4(), "local", "Local", True, 1024, 1000, 512, 1, 1024, 1, 1024, 1024
    )
    scope = f"{ROOT}/tenants/{tenant}"
    path = scope + "/databases"
    cancel = path + "/cancel"
    unavailable = Event()
    cancellations = []
    provider_calls = []

    def plan(org):
        assert org == tenant
        assert not unavailable.is_set(), "Receipt consulted the plan provider"
        provider_calls.append("plan")
        return quota

    def unused(*args, **kwargs):
        raise AssertionError("Unrelated service requested")

    def app(engine, initial=False):
        service = Hosting(
            sessionmaker(engine),
            plan,
            unused,
            (lambda **kw: Placement(tenant, node, "local", 1)) if initial else unused,
            (lambda _: "fixture-only") if initial else unused,
        )
        instance = create_app(verify=login, service=service)
        ProductLicenses(
            PRODUCT,
            {"local": {PRODUCT: ["reserve"]}},
            [Subscription(str(tenant), "local", "active", 0, int(time()) + 900)],
            required={"hosting.read": "reserve", "hosting.manage": "reserve"},
        ).install(instance)
        if not initial:

            @instance.middleware("http")
            async def lose_response(request, call_next):
                response = await call_next(request)
                if request.method == "POST" and request.url.path == cancel:
                    cancellations.append(response.status_code)
                    if response.status_code == 200:
                        # The actual service committed. The operator receives an error.
                        unavailable.set()
                        return JSONResponse(
                            {"detail": "Synthetic reply unavailable"}, 503
                        )
                return response

        return instance

    @contextmanager
    def acting(origin, username, secret):
        token = login.local(str(tenant), username, secret)["token"]
        try:
            with Client(
                base_url=origin,
                trust_env=False,
                follow_redirects=False,
                headers={"Authorization": "Bearer " + token},
            ) as client:
                yield client
        finally:
            login.logout(token)
            assert login.resolve(token) is None

    with _loopback(app(source, initial=True)) as origin:
        with acting(origin, "operator", password) as client:
            result = client.post(path, json={"engine": "postgresql", "name": "offline"})
            assert result.status_code == 201
            (row,) = client.get(path).json()["items"]
            before = client.get(scope + "/usage").json()
            assert row["status"] == "queued" and before["hosting_database_count"] == 1
    pg(
        "pg_dump",
        "-Fc",
        "--schema=hosting",
        "-f",
        "hosting-browser.dump",
        "hosting_browser_source",
    )
    pg(
        "pg_restore",
        "-e",
        "-1",
        "-d",
        "hosting_browser_restore",
        "hosting-browser.dump",
    )
    original = snapshot(source)
    assert original == snapshot(restored)
    review = {
        k: row[k]
        for k in (
            "id",
            "project_id",
            "node_id",
            "database_name",
            "engine",
            "storage_mb",
        )
    }
    receipt = cancel + "/status?id=" + row["id"]
    expected = dict(review, tenant_id=str(tenant), status="cancelled")

    instance = app(restored)
    if browser:
        instance.mount("/", StaticFiles(directory=BUILD, html=True))
    with _loopback(instance) as origin:

        def verify():
            assert cancellations == [200] and unavailable.is_set()
            count = len(provider_calls)
            saved = snapshot(restored)
            with acting(origin, "observer", alternate) as client:
                assert client.get(receipt).status_code == 404
            with acting(origin, "operator", password) as client:
                result = client.get(receipt)
                assert result.status_code == 200 and result.json() == expected
                assert "no-store" in result.headers["cache-control"]
                assert client.get(scope + "/usage").json() == {
                    **before,
                    "hosting_database_count": 0,
                    "hosting_database_storage_bytes": 0,
                }
            with sessionmaker(restored)() as db:
                final = db.scalars(select(HostingDatabase)).one()
                assert final.status == "cancelled" and final.completed_at is not None
                events = db.scalars(select(Audit)).all()
                assert sorted(e.action for e in events) == [
                    "hosting.database.cancelled",
                    "hosting.database.create",
                ]
                assert all(
                    e.actor == owner
                    and e.resource_id == final.id
                    and e.tenant_id == tenant
                    for e in events
                )
            assert snapshot(source) == original and snapshot(restored) == saved
            assert len(provider_calls) == count

        yield origin, str(tenant), password, login, review, expected, verify, acting


def exercise(page, origin, tenant, password, login, review, expected, verify, acting):
    path = f"{ROOT}/tenants/{tenant}/databases"
    page.set_viewport_size({"width": 360, "height": 1050})
    token = sign_in(page, origin, ROOT, tenant, password, login)

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    button("Review cancellation").wait_for()
    fields = page.locator("flt-semantics input, flt-semantics textarea")
    enter_field(page, fields.first, review["id"], obscured=False)
    with reply(page, origin, path, "GET") as initial:
        button("Review cancellation").click()
    assert initial.value.status == 200
    button("Keep reservation").click()
    with reply(page, origin, path, "GET") as again:
        button("Review cancellation").click()
    assert again.value.status == 200
    with reply(page, origin, path + "/cancel", "POST") as save:
        button("Confirm cancellation").click()
    assert save.value.status == 503
    button("Check cancellation receipt").wait_for()
    assert not button("Review cancellation").count()
    assert not button("Confirm cancellation").count()
    with reply(
        page, origin, path + "/cancel/status?id=" + review["id"], "GET"
    ) as receipt:
        button("Check cancellation receipt").click()
    assert receipt.value.status == 200 and receipt.value.json() == expected
    button("Check cancellation receipt").wait_for(state="hidden")
    button("Review cancellation").wait_for()
    sign_out(page, origin, ROOT, token, login)
    assert not button("Review cancellation").count()
    verify()


def http_only(origin, tenant, password, login, review, expected, verify, acting):
    # Supplementary local check of the real service, independent of a Flutter build.
    path = f"{ROOT}/tenants/{tenant}/databases"
    with acting(origin, "operator", password) as client:
        assert client.get(
            path + "/cancel/status", params={"id": review["id"]}
        ).json() == {
            **expected,
            "status": "queued",
        }
        assert client.post(path + "/cancel", json=review).status_code == 503
        assert (
            client.get(path + "/cancel/status", params={"id": review["id"]}).json()
            == expected
        )
    verify()


def run(browser=True):
    with disposable() as (fresh, pg):
        engines = [
            fresh("hosting_browser_" + name) for name in ("source", "restore", "auth")
        ]
        try:
            with fixture(*engines, pg, browser=browser) as args:
                if browser:
                    run_local(ROOT, args, exercise, [200, 503, 200])
                else:
                    http_only(*args)
        finally:
            for engine in engines:
                engine.dispose()
    print(
        "Hosting restored cancellation and offline receipt passed",
        "in compiled narrow Chromium" if browser else "over local HTTP",
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--http-only", action="store_true")
    run(browser=not parser.parse_args().http_only)
