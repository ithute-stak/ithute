"""Compare a synthetic delivery note after a committed but unavailable reply."""

import argparse
from base64 import b64encode
from hashlib import file_digest
import json
from urllib.parse import urlsplit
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
from .fixture_login import configured_fixture_login
from ithute_shared.login import initialize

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
        login = configured_fixture_login(PRODUCT, auth)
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
            # The real compiled app must carry its own licensed font assets.
            # A successful Material button interaction is not visual proof:
            # Chromium can expose action semantics while fontless static
            # text has zero size and never enters the accessibility tree.
            manifest = json.loads((BUILD / "assets/FontManifest.json").read_text())
            family = next(item for item in manifest if item["family"] == "Roboto")
            faces = {item["asset"] for item in family["fonts"]}
            font_source = BUILD.parent.parent / "fonts"
            font_names = ("Regular", "Medium", "Bold", "Italic")
            for name in font_names:
                relative = f"fonts/Roboto-{name}.ttf"
                assert relative in faces, "Missing compiled Roboto face"
                compiled = BUILD / "assets" / relative
                with compiled.open("rb") as actual, (font_source / f"Roboto-{name}.ttf").open("rb") as expected:
                    assert file_digest(actual, "sha256").digest() == file_digest(expected, "sha256").digest()
            assert (BUILD / "assets/fonts/Roboto_LICENSE.txt").read_bytes() == (
                font_source / "Roboto_LICENSE.txt").read_bytes()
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
            served_fonts = set()
            blocked_font_hosts = set()

            def font_response(response):
                if response.url.startswith(origin + "/assets/fonts/Roboto-") and response.status == 200:
                    served_fonts.add(urlsplit(response.url).path.rsplit("/", 1)[-1])

            def font_failure(request):
                url = urlsplit(request.url)
                if url.hostname in {"fonts.gstatic.com", "fonts.googleapis.com"} or (
                    url.hostname and url.hostname != "127.0.0.1" and url.path.endswith((".ttf", ".woff", ".woff2"))
                ):
                    blocked_font_hosts.add(url.hostname)

            page.on("response", font_response)
            page.on("requestfailed", font_failure)
            token = sign_in(page, origin, ROOT, str(tenant), password, login)
            print("Loopback compiled fonts:", sorted(served_fonts),
                  "blocked external font hosts:", sorted(blocked_font_hosts), flush=True)
            assert "Roboto-Regular.ttf" in served_fonts, "Bundled regular font not loaded from loopback"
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
                # The generic empty-field helper is deliberately strict: it
                # is not appropriate for an editor prefilled with one. Wait
                # for the actual focused editor to settle on that value, then
                # replace its selected text in one genuine keyboard action.
                # Avoid an intermediate empty Flutter frame and reject focus
                # on a different field (including the preceding description).
                focused_quantity = """expected => {
                  let e = document.activeElement;
                  while (e?.shadowRoot?.activeElement) e = e.shadowRoot.activeElement;
                  return (e instanceof HTMLInputElement || e instanceof HTMLTextAreaElement)
                    && !e.disabled && !e.readOnly && e.value === expected;
                }"""
                def settle_quantity(expected):
                    page.wait_for_function(focused_quantity, arg=expected)
                    page.evaluate(
                        "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true))))"
                    )
                    page.wait_for_function(focused_quantity, arg=expected)

                settle_quantity("1")
                page.keyboard.press("Control+A")
                page.keyboard.insert_text(str(FIELDS["items"][0]["quantity"]))
                settle_quantity(str(FIELDS["items"][0]["quantity"]))
            except Exception:
                print("Quantity editing state:", page.evaluate("""() => {
                  let e = document.activeElement;
                  while (e?.shadowRoot?.activeElement) e = e.shadowRoot.activeElement;
                  return {tag: e?.tagName, type: e?.type, inputMode: e?.inputMode,
                    editable: e instanceof HTMLInputElement || e instanceof HTMLTextAreaElement,
                    empty: e?.value === '', matchesInitial: e?.value === '1',
                    matchesExpected: e?.value === '2', disabled: e?.disabled === true,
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
            expected_line = f"{FIELDS['items'][0]['quantity']} × {FIELDS['items'][0]['description']}"
            expected_heading = "Check delivery details"
            old_line = "1 × Parcel"
            save_button = button("Save delivery note")
            # A 200 preparation response alone does not prove that the Flutter
            # state has committed the review. First wait for the real action,
            # then inspect the rendered summary *before* any save request.
            # Chromium sometimes exposes Flutter static text through its AX
            # tree rather than a standalone DOM text/aria-label locator.
            cdp = page.context.new_cdp_session(page)
            cdp.send("Accessibility.enable")

            def inspect_review():
                tree = cdp.send("Accessibility.getFullAXTree")["nodes"]
                ax = []
                all_ax = set()
                for node in tree:
                    if node.get("ignored"):
                        continue
                    labels = []
                    for key in ("name", "value"):
                        value = node.get(key, {}).get("value")
                        if isinstance(value, str):
                            labels.extend(part.strip() for part in value.splitlines())
                    matches = {part for part in labels if part in (
                        expected_heading, expected_line, old_line,
                    )}
                    all_ax.update(matches)
                    # A real accessible, exact line must have a rendered box
                    # on screen. Do not accept offscreen or ignored AX nodes.
                    if matches and node.get("backendDOMNodeId"):
                        try:
                            quad = cdp.send("DOM.getBoxModel", {
                                "backendNodeId": node["backendDOMNodeId"],
                            })["model"]["border"]
                            x, y = quad[0::2], quad[1::2]
                            if (max(x) > max(0, min(x)) and max(y) > max(0, min(y))
                                    and min(x) < page.viewport_size["width"]
                                    and min(y) < page.viewport_size["height"]):
                                ax.extend(matches)
                        except Exception:
                            pass
                dom = {}
                for label in (expected_heading, expected_line, old_line):
                    locator = page.get_by_text(label, exact=True).or_(
                        page.locator(f'[aria-label="{label}"]'))
                    visible = False
                    for i in range(locator.count()):
                        element = locator.nth(i)
                        r = element.bounding_box()
                        if (r and element.is_visible()
                                and r["x"] + r["width"] > 0 and r["y"] + r["height"] > 0
                                and r["x"] < page.viewport_size["width"]
                                and r["y"] < page.viewport_size["height"]):
                            visible = True
                    dom[label] = visible
                    if label == old_line:
                        assert not locator.count(), "Review retains old quantity"
                assert old_line not in all_ax, "Old quantity in accessibility tree"
                # This bounded diagnostic records fixture matches only, never
                # arbitrary account identifiers, tokens or editing values.
                report = page.locator("flt-semantics").evaluate_all(
                    """(nodes, fields) => nodes.slice(0, 80).map(e => {
                        const r = e.getBoundingClientRect();
                        const s = e.getAttribute('aria-label') || e.textContent || '';
                        return {role: e.getAttribute('role'), bounds: [
                          Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)
                        ], known: fields.filter(f => s.includes(f)),
                          length: s.length};
                    })""",
                    [expected_heading, expected_line, old_line, "Parcel",
                     FIELDS["company"], FIELDS["party"], FIELDS["detail"],
                     FIELDS["issued"], "Edit details", "Save delivery note",
                     "Unable to verify the document owner", "Review delivery note"],
                )
                print("Rendered review semantics:", {"DOM": dom, "AX": sorted(set(ax)),
                    "AX exact including offscreen": sorted(all_ax),
                    "nodes": report}, flush=True)
                return {label for label, visible in dom.items() if visible} | set(ax)

            try:
                save_button.wait_for(state="visible")
                # Reconcile the actual scrollable viewport from a visible
                # control in the product, not a scripted DOM mutation.
                bounds = save_button.bounding_box()
                assert bounds is not None
                page.mouse.move(bounds["x"] + bounds["width"] / 2,
                                bounds["y"] + bounds["height"] / 2)
                observed = set()
                for delta in (0, -350, -350, 350, 350):
                    if delta:
                        page.mouse.wheel(0, delta)
                    page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
                    visible = inspect_review()
                    assert old_line not in visible, "Review displayed old quantity"
                    observed.update(visible)
                    if {expected_heading, expected_line} <= observed:
                        break
                assert expected_heading in observed, "Rendered review heading not accessible"
                assert expected_line in observed, "Rendered exact reviewed item not accessible"
                save_button.wait_for(state="visible")
            except Exception:
                try:
                    inspect_review()
                except Exception as diagnostic_error:
                    print("Review diagnostic:", type(diagnostic_error).__name__, flush=True)
                # A bounded crop of the synthetic signed-in review, only when
                # the actual save control exists. No credentials or input
                # fields from the sign-in screen are captured.
                if save_button.is_visible():
                    bounds = save_button.bounding_box()
                    if bounds:
                        top = max(0, bounds["y"] - 440)
                        height = min(page.viewport_size["height"] - top,
                                     bounds["y"] + bounds["height"] - top)
                        if height > 0:
                            picture = page.screenshot(type="jpeg", quality=45, clip={
                                "x": 0, "y": top, "width": page.viewport_size["width"],
                                "height": height,
                            })
                            if len(picture) <= 45000:
                                encoded = b64encode(picture).decode("ascii")
                                for offset in range(0, len(encoded), 3000):
                                    print("SYNTHETIC_REVIEW_JPEG", offset,
                                          encoded[offset:offset+3000], flush=True)
                raise
            finally:
                cdp.detach()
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
