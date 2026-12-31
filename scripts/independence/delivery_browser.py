"""Compare a synthetic delivery note after a committed but unavailable reply."""

import argparse
from contextlib import ExitStack, contextmanager
from pathlib import Path
from secrets import token_urlsafe
from time import time
from unittest.mock import patch
from uuid import UUID, uuid4, uuid5

from cryptography.fernet import Fernet
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from httpx import Client, Response
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from ithute_business_documents import create_app, storage
from ithute_business_documents.service import BusinessDocuments
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize

from .browser_controls import enter_field, reply, run_local, sign_in, sign_out, type_focused_field
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot

PRODUCT = "business_documents"
ROOT = "/api/v1/" + PRODUCT
BUILD = Path(__file__).resolve().parents[2] / "products/business_documents/frontend/build/web"
FIELDS = dict(company="Synthetic Logistics", party="Synthetic Recipient",
              detail="Example warehouse", issued="2026-12-30",
              items=[dict(description="Parcel", quantity=2)])


def run(browser=True):
    if not __debug__:
        raise RuntimeError("Assertions required")
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored, auth = (fresh("delivery_browser_" + x) for x in ("source", "restore", "auth"))
        for engine in (source, restored, auth):
            stack.callback(engine.dispose)
        tenant, subject, other, owner, other_owner = (uuid4() for _ in range(5))
        storage.initialize(source)
        initialize(auth, PRODUCT)
        with source.begin() as db:
            db.execute(storage.Owner.__table__.insert(), [
                dict(id=oid, tenant_id=tenant, subject=str(actor),
                     address=f"{actor}@example.invalid", status="active")
                for oid, actor in ((owner, subject), (other_owner, other))
            ])
        login = ProductLogin(PRODUCT, auth)
        password, alternate = token_urlsafe(24), token_urlsafe(24)
        login.provision(str(tenant), str(subject), "operator",
                        ["documents.read", "documents.write"], password=password)
        login.provision(str(tenant), str(other), "observer",
                        ["documents.read"], password=alternate)

        cipher = Fernet(Fernet.generate_key())
        path = f"{ROOT}/tenants/{tenant}/delivery-notes"
        saves = []

        def unused(*_args, **_kwargs):
            raise AssertionError("Unexpected external document provider")

        stack.enter_context(patch("ithute_document_engine.documents.httpx.post", side_effect=unused))

        def application(engine, *, lose=False):
            service = BusinessDocuments(sessions=sessionmaker(engine),
                                        encrypt=lambda v: cipher.encrypt(v.encode()).decode(),
                                        decrypt=lambda v: cipher.decrypt(v.encode()).decode(),
                                        digest=None, worker_url="http://unused.invalid")
            app = create_app(verify=login, service=service)
            ProductLicenses(PRODUCT, {"local": {PRODUCT: ["documents"]}},
                            [Subscription(str(tenant), "local", "active", 0, int(time()) + 900)],
                            required={"documents.read": "documents", "documents.write": "documents"}).install(app)
            if lose:
                @app.middleware("http")
                async def unavailable_reply(request, call_next):
                    response = await call_next(request)
                    if request.method == "POST" and request.url.path == path:
                        saves.append(response.status_code)
                        if response.status_code == 200:
                            return JSONResponse({"detail": "Synthetic lost reply"}, 503)
                    return response
            return app

        @contextmanager
        def acting(origin, name="operator", secret=password):
            token = login.local(str(tenant), name, secret)["token"]
            try:
                with Client(base_url=origin, trust_env=False, follow_redirects=False,
                            headers={"Authorization": "Bearer " + token}) as client:
                    yield client
            finally:
                login.logout(token)
                assert login.resolve(token) is None

        with _loopback(application(source)) as origin, acting(origin) as client:
            prepared = client.get(path)
            assert prepared.status_code == 200
            first = client.post(path, json={**prepared.json(), **FIELDS, "detail": "Earlier note"})
            assert first.status_code == 200 and first.json()["reference"] == "DLV-2026-000001"
        pg("pg_dump", "-Fc", "--schema=business_documents", "-f", "delivery-browser.dump", "delivery_browser_source")
        pg("pg_restore", "-e", "-1", "-d", "delivery_browser_restore", "delivery-browser.dump")
        before = snapshot(source)
        assert before == snapshot(restored)

        app = application(restored, lose=True)
        if browser:
            app.mount("/", StaticFiles(directory=BUILD, html=True))
        origin = stack.enter_context(_loopback(app))

        def receipt_path(request):
            return path + "/receipt?request_id=" + request["request_id"]

        def check(result, request):
            expected = {**request, "revision": 1, "reference": "DLV-2026-000002"}
            status = result.status_code if isinstance(result, Response) else result.status
            assert status == 200 and "no-store" in result.headers["cache-control"]
            key = uuid5(UUID(request["owner_id"]), "delivery:" + UUID(request["request_id"]).hex)
            assert result.json() == {**expected, "id": str(key)}

        def verify(request, committed):
            assert saves == [200]
            with acting(origin, "observer", alternate) as client:
                assert client.get(receipt_path(request)).status_code == 404
            with acting(origin) as client:
                check(client.get(receipt_path(request)), request)
                listing = client.get(f"{ROOT}/tenants/{tenant}/documents").json()["items"]
                assert len(listing) == 2
                assert {entry["revision"] for entry in listing} == {1}
            assert before == snapshot(source) and committed == snapshot(restored)
            archive, series, _, activity, _ = storage.tables
            with restored.connect() as db:
                assert len(db.execute(select(archive)).all()) == 2
                assert db.scalar(select(series.c.number)) == 2
                assert len(db.execute(select(activity)).all()) == 2

        def exercise(page, *_):
            page.set_viewport_size({"width": 360, "height": 1500})
            token = sign_in(page, origin, ROOT, str(tenant), password, login)
            button = lambda label: page.get_by_role("button", name=label, exact=True)
            button("New delivery note").click()
            # Establish real editing focus with a user click, then traverse
            # the form by keyboard. A narrow Flutter web semantics overlay
            # can scroll a subsequent click beneath another control. The
            # widget regression verifies this exact traversal; the browser
            # still has to type and retain every value in the actual editor.
            entries = (
                ("Issuing company", FIELDS["company"]), ("Recipient", FIELDS["party"]),
                ("Delivery address", FIELDS["detail"]), ("Issue date", FIELDS["issued"]),
                ("Item 1", FIELDS["items"][0]["description"]),
            )
            first_label, first_value = entries[0]
            print("Entering delivery field:", first_label, flush=True)
            enter_field(
                page, page.locator(f'flt-semantics input[aria-label^="{first_label}"]'),
                first_value, obscured=False,
            )
            for label, value in entries[1:]:
                print("Tab to delivery field:", label, flush=True)
                page.keyboard.press("Tab")
                try:
                    type_focused_field(page, value)
                except Exception:
                    # Only non-sensitive focus state, never the actual value.
                    print("Delivery focus state:", page.evaluate("""() => {
                      let e = document.activeElement;
                      while (e?.shadowRoot?.activeElement) e = e.shadowRoot.activeElement;
                      return { tag: e?.tagName, editable: e instanceof HTMLInputElement ||
                        e instanceof HTMLTextAreaElement, empty: e?.value === '',
                        disabled: e?.disabled === true, readOnly: e?.readOnly === true };
                    }"""), flush=True)
                    raise
            # On the description the ordinary Flutter Next action moves
            # to the quantity, even if Chromium switches between a text and
            # numeric editor. Actually replace the quantity instead of
            # depending on Chromium exposing the prefilled value immediately.
            # Both the app review and exact POST must contain the changed
            # integer; writing into a different control cannot pass.
            print("Next to delivery field: Quantity 1", flush=True)
            page.keyboard.press("Enter")
            try:
                page.wait_for_function("""() => {
                  let e = document.activeElement;
                  while (e?.shadowRoot?.activeElement) e = e.shadowRoot.activeElement;
                  return (e instanceof HTMLInputElement || e instanceof HTMLTextAreaElement)
                    && !e.disabled && !e.readOnly;
                }""")
                page.keyboard.press("Control+A")
                page.keyboard.press("Backspace")
                type_focused_field(page, str(FIELDS["items"][0]["quantity"]))
            except Exception:
                print("Quantity editing state:", page.evaluate("""() => {
                  let e = document.activeElement;
                  while (e?.shadowRoot?.activeElement) e = e.shadowRoot.activeElement;
                  return {tag: e?.tagName, type: e?.type, inputMode: e?.inputMode,
                    editable: e instanceof HTMLInputElement || e instanceof HTMLTextAreaElement,
                    empty: e?.value === '', disabled: e?.disabled === true,
                    readOnly: e?.readOnly === true};
                }"""), flush=True)
                raise
            # The normal Next action leaves the edited quantity for Add
            # item. Tab moves to Review (also checked in the narrow widget
            # case). Activation stays deliberate and the exact GET must
            # succeed before any attempt to save.
            print("Review delivery note with keyboard", flush=True)
            page.keyboard.press("Enter")
            page.keyboard.press("Tab")
            with reply(page, origin, path, "GET") as prepare:
                page.keyboard.press("Enter")
            assert prepare.value.status == 200
            request = {**prepare.value.json(), **FIELDS}
            # The review heading receives actual Flutter focus so the
            # operator starts at the summary, not below it at the buttons.
            # The accessibility engine can expose static labels as text
            # nodes or aria-labels; both must match the exact reviewed item.
            heading = page.get_by_role("heading", name="Check delivery details", exact=True).or_(
                page.get_by_text("Check delivery details", exact=True)).or_(
                page.locator('[aria-label="Check delivery details"]'))
            heading.first.wait_for(state="visible")
            expected_line = f"{FIELDS['items'][0]['quantity']} × {FIELDS['items'][0]['description']}"
            line = page.get_by_text(expected_line, exact=True).or_(
                page.locator(f'[aria-label="{expected_line}"]'))
            # Locate the exact content in the accessibility tree before
            # deliberately saving. Ordinary scrolling is allowed because
            # Flutter only exposes semantic nodes in the visible viewport.
            try:
                line.first.wait_for(state="visible", timeout=2500)
            except Exception:
                page.mouse.move(180, 750)
                page.mouse.wheel(-600)
                try:
                    line.first.wait_for(state="visible", timeout=2500)
                except Exception:
                    page.mouse.wheel(500)
                    try:
                        line.first.wait_for(state="visible")
                    except Exception:
                        # The fixture strings are synthetic; report only whether
                        # the exact text or label was present, never user data.
                        nodes = page.locator("flt-semantics").evaluate_all(
                            """(nodes, value) => ({
                                count: nodes.length,
                                text: nodes.some(e => e.textContent?.trim() === value),
                                label: nodes.some(e => e.getAttribute('aria-label') === value)
                            })""", expected_line)
                        print("Reviewed-line semantic presence:", nodes, flush=True)
                        raise
            assert not page.get_by_text("1 × Parcel", exact=True).count()
            assert not page.locator('[aria-label="1 × Parcel"]').count()
            button("Save delivery note").wait_for()
            with reply(page, origin, path, "POST") as save:
                button("Save delivery note").click()
            assert save.value.status == 503
            assert save.value.request.post_data_json == request
            committed = snapshot(restored)
            button("Check saved note").wait_for()
            with reply(page, origin, receipt_path(request), "GET") as found:
                button("Check saved note").click()
            check(found.value, request)
            button("New delivery note").wait_for()
            assert not button("Retry same request").count()
            sign_out(page, origin, ROOT, token, login)
            verify(request, committed)

        if browser:
            run_local(ROOT, (origin,), exercise, [200, 503, 200])
        else:
            with acting(origin) as client:
                request = {**client.get(path).json(), **FIELDS}
                assert client.get(receipt_path(request)).status_code == 404
                assert client.post(path, json=request).status_code == 503
                committed = snapshot(restored)
                check(client.get(receipt_path(request)), request)
            verify(request, committed)
    print("Reviewed delivery note matched after committed lost reply and restore;",
          "compiled Chromium" if browser else "local HTTP")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--http-only", action="store_true")
    run(browser=not parser.parse_args().http_only)
