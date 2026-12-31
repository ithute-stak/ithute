"""Exercise two independent local Hardware operators using a disposable store."""

from contextlib import contextmanager
from pathlib import Path
from secrets import token_urlsafe
from time import time
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from ithute_hardware import create_app, storage
from ithute_hardware.service import Binding, Hardware
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize
from .browser_controls import activate, enter_field
from .measure_tenant_sessions import _loopback
from .rehearse import disposable

BUILD = Path(__file__).resolve().parents[2] / "products/hardware/frontend/build/web"
ROOT = "/api/v1/hardware"


@contextmanager
def fixture(engine):
    tenant, server, first, second = [uuid4() for _ in range(4)]
    initialize(engine, "hardware")
    storage.initialize(engine)
    sessions = sessionmaker(engine)
    with sessions.begin() as db:
        db.add(storage.Account(tenant_id=tenant))

    def directory(org, node):
        assert (org, node) == (tenant, server)
        return Binding(org, node, "Test station")

    def no_sampling(*args):
        raise AssertionError("Unexpected reading")

    login = ProductLogin("hardware", engine)
    password, alternate = token_urlsafe(24), token_urlsafe(24)
    for actor, name, secret in [
        (first, "operator", password),
        (second, "alternate", alternate),
    ]:
        login.provision(
            str(tenant),
            str(actor),
            name,
            ["hardware.read", "hardware.manage", "platform.owner"],
            password=secret,
        )
    app = create_app(verify=login, service=Hardware(sessions, directory, no_sampling))
    ProductLicenses(
        "hardware",
        {"local": {"hardware": ["view", "manage"]}},
        [Subscription(str(tenant), "local", "active", 0, int(time()) + 900)],
        required={"hardware.read": "view", "hardware.manage": "manage"},
    ).install(app)
    app.mount("/", StaticFiles(directory=BUILD, html=True))
    other = login.local(str(tenant), "alternate", alternate)["token"]
    prefix = f"{ROOT}/tenants/{tenant}"
    with _loopback(app) as origin, httpx.Client(
        base_url=origin,
        trust_env=False,
        follow_redirects=False,
        headers={"Authorization": "Bearer " + other},
    ) as client:
        created = client.post(
            prefix + "/equipment", json={"tag": "LAB", "server_id": str(server)}
        )
        assert created.status_code == 201
        url = prefix + "/equipment/" + created.json()["id"] + "/maintenance"
        deadline = int(time()) + 1800

        def set_window(until):
            response = client.put(url, json={"until": until})
            assert response.status_code == 200 and response.json() == {"until": until}

        set_window(deadline)

        def intervene():
            set_window(None)
            set_window(deadline)

        def check(receipt):
            assert receipt["tenant_id"] == str(tenant)
            assert receipt["revision"] == 4 and receipt["previous"] == deadline
            assert receipt["until"] is None and receipt["tag"] == "LAB"
            assert receipt["equipment_id"] == created.json()["id"]
            with sessions() as db:
                assert (
                    db.scalars(select(storage.Equipment)).one().maintenance_until
                    is None
                )
                actions = db.scalars(
                    select(storage.Audit).filter_by(action="maintenance")
                ).all()
                assert len(actions) == 4
                assert [str(row.id) for row in actions if row.actor == first] == [
                    receipt["audit_id"]
                ]
                assert sum(row.actor == second for row in actions) == 3

        try:
            yield origin, str(tenant), password, intervene, check, login
        finally:
            login.logout(other)


def exercise(page, origin, tenant, password, intervene, check, login):
    path = f"{ROOT}/tenants/{tenant}/maintenance-review"

    def press(label):
        page.get_by_role("button", name=label, exact=True).click()

    def reply(endpoint, method):
        return page.expect_response(
            lambda r: r.url == origin + endpoint and r.request.method == method
        )

    page.goto(origin)
    activate(page, "Sign in to this product").click()
    fields = page.locator("flt-semantics input, flt-semantics textarea")
    fields.nth(2).wait_for(state="visible")
    for index, value in enumerate((tenant, "operator", password)):
        enter_field(page, fields.nth(index), value, obscured=index == 2)
    with reply(ROOT + "/session", "GET") as session:
        with reply(ROOT + "/auth/login", "POST") as signin:
            press("Sign in")
        assert signin.value.status == 200
    assert session.value.status == 200 and session.value.json()["tenant"] == tenant
    token = signin.value.json()["token"]
    assert login.resolve(token).tenant == tenant

    def review(revision):
        with reply(path + "?tag=LAB", "GET") as preview:
            press("Check equipment")
        assert preview.value.status == 200
        assert preview.value.json()["revision"] == revision
        press("Clear window")

    page.get_by_role("button", name="Check equipment", exact=True).wait_for()
    enter_field(page, fields.first, "LAB", obscured=False)
    review(2)
    press("Cancel")
    press("Clear window")
    page.get_by_role("button", name="Confirm change", exact=True).wait_for()
    intervene()
    with reply(path, "POST") as stale:
        press("Confirm change")
    assert stale.value.status == 409
    review(4)
    with reply(path, "POST") as accepted:
        press("Confirm change")
    assert accepted.value.status == 200
    check(accepted.value.json())
    page.get_by_role("button", name="Check equipment", exact=True).wait_for()
    with reply(ROOT + "/auth/logout", "POST") as logout:
        press("Sign out")
    assert logout.value.status == 200 and login.resolve(token) is None
    page.get_by_role("button", name="Verify session", exact=True).wait_for()
    assert not page.get_by_role("button", name="Check equipment", exact=True).count()


def run():
    from playwright.sync_api import sync_playwright

    with disposable() as (fresh, _):
        engine = fresh("hardware_browser")
        try:
            with fixture(engine) as args, sync_playwright() as driver:
                browser = driver.chromium.launch(
                    args=[
                        "--disable-background-networking",
                        "--no-proxy-server",
                        "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                    ]
                )
                try:
                    context = browser.new_context(
                        service_workers="block", viewport={"width": 900, "height": 2100}
                    )
                    origin = args[0]
                    context.route(
                        "**/*",
                        lambda route: (
                            route.continue_()
                            if route.request.url.startswith(origin + "/")
                            else route.abort()
                        ),
                    )
                    page = context.new_page()
                    page.set_default_timeout(15000)
                    statuses = []

                    def record(response):
                        request = response.request
                        if urlsplit(response.url).path.startswith(ROOT + "/"):
                            statuses.append((request.method, response.status))

                    page.on("response", record)
                    try:
                        exercise(page, *args)
                        assert [s for method, s in statuses if method == "POST"] == [
                            200,
                            409,
                            200,
                            200,
                        ]
                    finally:
                        print(
                            "Hardware synthetic request methods and statuses", statuses
                        )
                finally:
                    browser.close()
        finally:
            engine.dispose()
    print(
        "Compiled Hardware sign-in, stale window rejection, clear and sign-out passed"
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    run()
