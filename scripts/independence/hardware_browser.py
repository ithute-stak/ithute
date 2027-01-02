"""Exercise two independent local Hardware operators using a disposable store."""

from contextlib import contextmanager
from pathlib import Path
from secrets import token_urlsafe
from time import time
from uuid import uuid4

import httpx
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from ithute_hardware import create_app, storage
from ithute_hardware.service import Binding, Hardware
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize
from .browser_controls import enter_field, reply, run_local, sign_in, sign_out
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

    token = sign_in(page, origin, ROOT, tenant, password, login)
    fields = page.locator("flt-semantics input, flt-semantics textarea")

    def review(revision):
        with reply(page, origin, path + "?tag=LAB", "GET") as preview:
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
    with reply(page, origin, path, "POST") as stale:
        press("Confirm change")
    assert stale.value.status == 409
    review(4)
    with reply(page, origin, path, "POST") as accepted:
        press("Confirm change")
    assert accepted.value.status == 200
    check(accepted.value.json())
    page.get_by_role("button", name="Check equipment", exact=True).wait_for()
    sign_out(page, origin, ROOT, token, login)
    assert not page.get_by_role("button", name="Check equipment", exact=True).count()


def run():
    with disposable() as (fresh, _):
        engine = fresh("hardware_browser")
        try:
            with fixture(engine) as args:
                run_local(ROOT, args, exercise, [200, 409, 200, 200])
        finally:
            engine.dispose()
    print(
        "Compiled Hardware sign-in, stale window rejection, clear and sign-out passed"
    )
    # Separate candidate retains the original legacy/default check above and
    # proves exact historical readback after a real committed unavailable reply.
    from .hardware_maintenance_receipt import run as receipt_run
    receipt_run(browser=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    run()
