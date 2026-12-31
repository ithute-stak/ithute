"""Compare a restored synthetic threshold review after an unavailable reply."""

import argparse
from contextlib import ExitStack, contextmanager
from pathlib import Path
from secrets import token_urlsafe
from time import time
from uuid import uuid4

from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from httpx import Client, Response
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from ithute_operations import create_app, storage
from ithute_operations.service import Observation, Operations, Policy, now
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize

from .browser_controls import (
    enter_field, replace_focused_field, reply, run_local, sign_in, sign_out,
    track_compiled_fonts, verify_compiled_fonts,
)
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot

PRODUCT = "operations"
ROOT = "/api/v1/" + PRODUCT
BUILD = Path(__file__).resolve().parents[2] / "products/operations/frontend/build/web"
HOST = "synthetic.example.invalid"


def run(browser=True):
    if not __debug__:
        raise RuntimeError("Assertions required")
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored, auth = (fresh("threshold_browser_" + x) for x in ("source", "restore", "auth"))
        for engine in (source, restored, auth):
            stack.callback(engine.dispose)

        tenant, other, operator, observer, alternate = (uuid4() for _ in range(5))
        storage.initialize(source)
        initialize(auth, PRODUCT)
        with sessionmaker(source).begin() as db:
            db.add_all(storage.Account(tenant_id=org) for org in (tenant, other))

        login = ProductLogin(PRODUCT, auth)
        people = {
            "operator": (tenant, operator, token_urlsafe(24), ["operations.read", "operations.manage", "operations.collect"]),
            "observer": (tenant, observer, token_urlsafe(24), ["operations.read"]),
            "alternate": (other, alternate, token_urlsafe(24), ["operations.read", "operations.manage"]),
        }
        for name, (org, person, secret, rights) in people.items():
            login.provision(str(org), str(person), name, rights, password=secret)
        policy = Policy(backup_max_age_seconds=3600, backup_offsite_max_age_seconds=3600,
                        backup_require_offsite=False, operations_slo_target=0.99)
        observations, saves = [], []
        scope = f"{ROOT}/tenants/{tenant}"
        foreign = f"{ROOT}/tenants/{other}"
        path = scope + "/thresholds"
        query = path + "?hostname=" + HOST

        def observe(org, node):
            assert org == tenant
            observations.append(node)
            stamp = now()
            return Observation(tenant_id=org, server_id=node, observed_at=stamp,
                               cpu=21, memory=27, disks=[99], docker_installed=True,
                               docker_reachable=True, backup_finished=stamp, backup_success=True,
                               repository_healthy=True, applications={"fixture": "ok"})

        def unavailable(*_args):
            raise AssertionError("Receipt must not contact an observation provider")

        def app(engine, *, lose=False):
            instance = create_app(verify=login, service=Operations(
                sessionmaker(engine), unavailable if lose else observe, policy))
            ProductLicenses(
                PRODUCT, {"local": {PRODUCT: ["monitor"]}},
                [Subscription(str(org), "local", "active", 0, int(time()) + 900)
                 for org in (tenant, other)],
                required={"operations.read": "monitor", "operations.manage": "monitor"},
            ).install(instance)
            if lose:
                @instance.middleware("http")
                async def lose_response(request, call_next):
                    response = await call_next(request)
                    if request.method == "POST" and request.url.path == path:
                        saves.append(response.status_code)
                        if response.status_code == 200:
                            return JSONResponse({"detail": "Synthetic lost reply"}, 503)
                    return response
            return instance

        @contextmanager
        def acting(origin, name="operator"):
            org, _, secret, _ = people[name]
            token = login.local(str(org), name, secret)["token"]
            try:
                with Client(base_url=origin, trust_env=False, follow_redirects=False,
                            headers={"Authorization": "Bearer " + token}) as client:
                    yield client
            finally:
                login.logout(token)
                assert login.resolve(token) is None

        with _loopback(app(source)) as origin:
            with acting(origin) as client:
                r = client.post(scope + "/servers", json={"name": "Reviewed fixture", "hostname": HOST})
                assert r.status_code == 201
                node = r.json()["id"]
                assert client.post(scope + f"/servers/{node}/refresh").status_code == 200
                (incident,) = client.get(scope + "/incident-review", params={"hostname": HOST}).json()
                initial = client.get(query).json()
                assert initial["server_id"] == node and initial["revision"] == 0
            with acting(origin, "alternate") as client:
                r = client.post(foreign + "/servers", json={"name": "Separate fixture", "hostname": HOST})
                assert r.status_code == 201
                unrelated = client.get(foreign + "/thresholds", params={"hostname": HOST}).json()
                assert unrelated["server_id"] != node
        pg("pg_dump", "-Fc", "--schema=operations", "-f", "threshold-browser.dump", "threshold_browser_source")
        pg("pg_restore", "-e", "-1", "-d", "threshold_browser_restore", "threshold-browser.dump")
        before = snapshot(source)
        assert before == snapshot(restored)
        proposed = dict(initial["limits"], offline_alert_minutes=13)
        request = dict(server_id=node, hostname=HOST, revision=initial["revision"],
                       previous=initial["limits"], limits=proposed)
        expected = dict(initial, revision=initial["revision"] + 1, limits=proposed)

        instance = app(restored, lose=True)
        if browser:
            verify_compiled_fonts(BUILD)
            instance.mount("/", StaticFiles(directory=BUILD, html=True))
        origin = stack.enter_context(_loopback(instance))

        def check(result):
            status = result.status_code if isinstance(result, Response) else result.status
            assert status == 200 and "no-store" in result.headers["cache-control"]
            assert result.json() == expected

        def verify(committed):
            assert saves == [200] and len(observations) == 1
            with acting(origin, "observer") as client:
                check(client.get(query))
            with acting(origin, "alternate") as client:
                assert client.get(query).status_code == 403
                assert client.get(foreign + "/thresholds", params={"hostname": HOST}).json() == unrelated
            with acting(origin) as client:
                check(client.get(query))
                assert client.get(scope + "/incident-review", params={"hostname": HOST}).json() == [incident]
            assert snapshot(source) == before and snapshot(restored) == committed
            assert set(before) == set(committed)
            assert {key for key in before if before[key] != committed[key]} == {
                ("operations", "servers"), ("operations", "audit")
            }
            with sessionmaker(restored)() as db:
                event = db.scalars(select(storage.Audit).where(storage.Audit.action == "thresholds.update")).one()
                assert event.actor == operator and str(event.reference) == node

        def exercise(page, *_):
            page.set_viewport_size({"width": 360, "height": 1500})
            fonts_loaded = track_compiled_fonts(page, origin)
            token = sign_in(page, origin, ROOT, str(tenant), people["operator"][2], login)
            fonts_loaded()
            button = lambda label: page.get_by_role("button", name=label, exact=True)
            # Use the real Flutter text editors in widget order, as in
            # the already passing Hardware and Hosting compiled workflows.
            # Input labels can belong to ancestor semantics nodes, rather
            # than aria-label on the input itself. The native widget test
            # pins exact editor label/order and these GET/POST assertions
            # bind the typed values to the threshold route, not incidents.
            fields = page.locator("flt-semantics input, flt-semantics textarea")
            button("Load thresholds").wait_for()
            fields.first.wait_for(state="visible")
            enter_field(page, fields.first, HOST, obscured=False)
            with reply(page, origin, query, "GET") as loaded:
                button("Load thresholds").click()
            assert loaded.value.status == 200 and loaded.value.json() == initial
            button("Review changes").wait_for()
            # Hostname, CPU, memory, disk and offline minutes, then the
            # unrelated incident lookup. Preserve exact old/new value
            # verification at the actual focused editor.
            fields.nth(4).wait_for(state="visible")
            fields.nth(4).click()
            # Wait for the actual editing control to be attached before
            # replacing the prefilled value through normal keyboard input.
            old_value = str(initial["limits"]["offline_alert_minutes"])
            replace_focused_field(page, old_value, "13")
            button("Review changes").click()
            with reply(page, origin, path, "POST") as saved:
                button("Confirm thresholds").click()
            assert saved.value.status == 503 and saved.value.request.post_data_json == request
            committed = snapshot(restored)
            button("Compare current thresholds").wait_for()
            assert not button("Confirm thresholds").count()
            with reply(page, origin, query, "GET") as compared:
                button("Compare current thresholds").click()
            check(compared.value)
            button("Load thresholds").wait_for()
            assert not button("Compare current thresholds").count()
            sign_out(page, origin, ROOT, token, login)
            verify(committed)

        if browser:
            run_local(ROOT, (origin,), exercise, [200, 503, 200])
        else:
            with acting(origin) as client:
                assert client.get(query).json() == initial
                assert client.post(path, json=request).status_code == 503
                committed = snapshot(restored)
                check(client.get(query))
            verify(committed)
    print("Reviewed threshold comparison survived restore and a committed lost reply;",
          "compiled Chromium" if browser else "local HTTP")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--http-only", action="store_true")
    run(browser=not parser.parse_args().http_only)
