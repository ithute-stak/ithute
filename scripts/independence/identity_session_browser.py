"""Verify an uncertain selective Identity sign-out in a restored local test store."""

import argparse
from contextlib import ExitStack
from pathlib import Path
import re
from secrets import token_urlsafe

from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from httpx import Client
from sqlalchemy import select

from ithute_identity import create_app
from ithute_shared.login import ProductLogin, initialize
from ithute_shared.login.lifecycle import (
    Lifecycle,
    initialize as init_lifecycle,
    tickets,
)
from ithute_shared.login.storage import accounts, sessions
from ithute_shared.security import ProductSecurity, initialize as controls
from ithute_shared.security.storage import events

from .browser_controls import (
    activate, enter_field, reply, require_visible_review, run_local, sign_in, sign_out,
    track_compiled_fonts, verify_compiled_fonts,
)
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot

PRODUCT = "identity"
ROOT = "/api/v1/" + PRODUCT
BUILD = Path(__file__).resolve().parents[2] / "products/identity/frontend/build/web"


def run(browser=True, lost_redemption_reply=False):
    if not __debug__:
        raise RuntimeError("Assertions required")
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored = fresh("sessions_browser_source"), fresh(
            "sessions_browser_restore"
        )
        for engine in (source, restored):
            stack.callback(engine.dispose)
        tenant, foreign = "synthetic", "separate"
        subject, alternate = "fixture-operator", "fixture-other"
        password, separate = token_urlsafe(24), token_urlsafe(24)
        initialize(source, PRODUCT)
        controls(source, PRODUCT)
        init_lifecycle(source, PRODUCT)
        original = ProductLogin(
            PRODUCT, source, security=ProductSecurity(PRODUCT, source)
        )
        original.provision(
            tenant, subject, "operator", ["identity.read"], password=password
        )
        original.provision(
            foreign, alternate, "operator", ["identity.read"], password=separate
        )
        android = original.local(tenant, "operator", password, device="android")[
            "token"
        ]
        linux = original.local(tenant, "operator", password, device="linux")["token"]
        other = original.local(foreign, "operator", separate, device="android")["token"]
        before = snapshot(source)
        pg(
            "pg_dump",
            "-Fc",
            "--schema=product_login",
            "-f",
            "sessions-browser.dump",
            "sessions_browser_source",
        )
        pg(
            "pg_restore",
            "-e",
            "-1",
            "-d",
            "sessions_browser_restore",
            "sessions-browser.dump",
        )
        assert before == snapshot(restored)
        login = ProductLogin(
            PRODUCT, restored, security=ProductSecurity(PRODUCT, restored)
        )
        assert all(
            login.resolve(token) is not None for token in (android, linux, other)
        )
        prefix = f"{ROOT}/tenants/{tenant}/security/"
        listing, status, revoke = (
            prefix + path for path in ("sessions", "session-status", "sign-out-others")
        )
        saves = []
        redemptions = []
        redeem_path = ROOT + "/auth/account/redeem"
        lifecycle = Lifecycle(login)
        app = create_app(verify=login, lifecycle=lifecycle)

        @app.middleware("http")
        async def unavailable(request, call_next):
            result = await call_next(request)
            if request.method == "POST" and request.url.path == revoke:
                saves.append(result.status_code)
                if result.status_code == 200:
                    return JSONResponse({"detail": "Synthetic reply unavailable"}, 503)
            if request.method == "POST" and request.url.path == redeem_path and result.status_code == 204:
                redemptions.append(204)
                if lost_redemption_reply:
                    return JSONResponse({"detail": "Synthetic redemption response unavailable"}, 503,
                                        headers={"Cache-Control": "no-store"})
            return result

        if browser:
            verify_compiled_fonts(BUILD)
            app.mount("/", StaticFiles(directory=BUILD, html=True))
        origin = stack.enter_context(_loopback(app))

        def client(token):
            return stack.enter_context(
                Client(
                    base_url=origin,
                    trust_env=False,
                    follow_redirects=False,
                    headers={"Authorization": "Bearer " + token},
                )
            )

        def expectations(rows):
            assert len(rows) == 3
            (current,) = [r["id"] for r in rows if r["current"]]
            devices = {r["device"]: r["id"] for r in rows if not r["current"]}
            assert set(devices) == {"android", "linux"}
            ids = sorted(devices.values())
            return dict(sessions=ids, selected=[devices["android"]]), dict(
                product=PRODUCT,
                tenant=tenant,
                current=current,
                others=[devices["linux"]],
            )

        def verify(token, requested, expected, committed):
            assert saves == [200]
            assert login.resolve(android) is None
            assert login.resolve(linux).tenant == tenant
            assert login.resolve(token).tenant == tenant
            assert login.resolve(other).tenant == foreign
            assert client(android).get(status).status_code == 401
            assert client(other).get(status).status_code == 403
            result = client(token).get(status)
            assert result.status_code == 200 and result.json() == expected
            assert "no-store" in result.headers["cache-control"]
            assert committed == snapshot(restored) and before == snapshot(source)
            with restored.connect() as db:
                assert db.execute(
                    select(events.c.tenant, events.c.actor, events.c.reference).where(
                        events.c.action == "session.revoked"
                    )
                ).all() == [(tenant, subject, requested["selected"][0])]

        auth_path = ROOT + "/auth"

        def unauthenticated():
            return stack.enter_context(
                Client(base_url=origin, trust_env=False, follow_redirects=False)
            )

        def active_sessions():
            with restored.connect() as db:
                return set(db.execute(select(sessions.c.fingerprint)).scalars())

        def cycle(claim, signin, logout):
            """Complete both local account lifecycle paths, after the selective review."""
            outsider = login.resolve(other)
            assert outsider.tenant == foreign
            invited, replacement = token_urlsafe(24), token_urlsafe(24)
            anonymous = unauthenticated()

            def redeem(purpose, code, secret):
                body = dict(tenant=tenant, purpose=purpose, token=code, password=secret)
                before_claim = active_sessions()
                denied = anonymous.post(redeem_path, json={**body, "tenant": foreign})
                assert denied.status_code == 400
                assert code not in denied.text and secret not in denied.text
                claim(body)
                # Registration never auto-issues a session. Recovery revokes
                # previous sessions; neither may create an automatic one.
                after_claim = active_sessions()
                if purpose == "register":
                    assert after_claim == before_claim
                else:
                    assert after_claim < before_claim
                replay = anonymous.post(redeem_path, json=body)
                assert (
                    replay.status_code == 400
                    and replay.headers["cache-control"] == "no-store"
                )
                assert code not in replay.text and secret not in replay.text

            redeem("register", lifecycle.invite(tenant, "newcomer"), invited)
            new = signin("newcomer", invited)
            new_session = login.resolve(new)
            assert (
                new_session.tenant == tenant and new_session.permissions == frozenset()
            )
            new_subject = new_session.subject
            logout(new)
            assert login.resolve(new) is None

            # The Linux session deliberately survived the selected Android
            # sign-out. A subsequent owner recovery must now end that one,
            # without affecting the separate tenant's current session.
            assert login.resolve(linux).subject == subject
            redeem("recover", lifecycle.recover(tenant, subject), replacement)
            assert login.resolve(linux) is None
            assert client(linux).get(ROOT + "/session").status_code == 401
            assert login.resolve(other) == outsider
            assert (
                anonymous.post(
                    auth_path + "/login",
                    json=dict(tenant=tenant, username="operator", password=password),
                ).status_code
                == 401
            )
            current = signin("operator", replacement)
            grant = login.resolve(current)
            assert grant.tenant == tenant and grant.subject == subject
            assert grant.permissions == frozenset({"identity.read"})
            logout(current)
            assert login.resolve(current) is None and login.resolve(other) == outsider
            with restored.connect() as db:
                assert len(db.execute(select(accounts)).all()) == 3
                assert not db.execute(select(tickets)).first()
                actions = db.execute(
                    select(events.c.tenant, events.c.target, events.c.action).where(
                        events.c.action.in_(
                            [
                                "register.issued",
                                "register.completed",
                                "recover.issued",
                                "recover.completed",
                            ]
                        )
                    )
                ).all()
                assert (
                    set(actions)
                    == {
                        (tenant, new_subject, "register.issued"),
                        (tenant, new_subject, "register.completed"),
                        (tenant, subject, "recover.issued"),
                        (tenant, subject, "recover.completed"),
                    }
                    and len(actions) == 4
                )
            assert before == snapshot(source)

        def exercise(page, *_):
            page.set_viewport_size({"width": 360, "height": 1400})
            fonts_loaded = track_compiled_fonts(page, origin)
            token = sign_in(page, origin, ROOT, tenant, password, login)
            fonts_loaded()
            button = lambda label: page.get_by_role("button", name=label, exact=True)
            with reply(page, origin, listing, "GET") as loaded:
                button("Review other sessions").click()
            assert loaded.value.status == 200
            requested, expected = expectations(loaded.value.json())
            page.get_by_role("checkbox", name=re.compile("Android · Password")).click()
            with reply(page, origin, revoke, "POST") as saved:
                button("Confirm sign-out").click()
            assert (
                saved.value.status == 503
                and saved.value.request.post_data_json == requested
            )
            committed = snapshot(restored)
            button("Check sign-out status").wait_for()
            assert not button("Review other sessions").count()
            with reply(page, origin, status, "GET") as found:
                button("Check sign-out status").click()
            assert found.value.status == 200 and found.value.json() == expected
            button("Review other sessions").wait_for()
            assert not button("Confirm sign-out").count()
            verify(token, requested, expected, committed)
            sign_out(page, origin, ROOT, token, login)

            # Give the actual account forms a desktop viewport; the preceding
            # selective session review is still the original narrow browser.
            page.set_viewport_size({"width": 900, "height": 1100})

            def claim(body):
                page.goto(origin)
                activate(page, "Sign in to this product").click()
                button(
                    "Use invitation"
                    if body["purpose"] == "register"
                    else "Use recovery code"
                ).click()
                # A secured sign-in has four fields. Flutter updates its
                # semantics on a later frame after switching to redemption;
                # the third login field is already visible before that update.
                # Await the actual mode's button and three named editors,
                # rather than assuming the old third editor is the new one.
                from playwright.sync_api import expect

                save = button("Save password")
                fields = page.locator("flt-semantics input, flt-semantics textarea")
                labels = ("Tenant ID", "One-time code", "New password")
                editors = [
                    page.locator(
                        f'flt-semantics input[aria-label^="{label}"], '
                        f'flt-semantics textarea[aria-label^="{label}"]'
                    )
                    for label in labels
                ]
                try:
                    expect(save).to_be_visible()
                    expect(fields).to_have_count(3)
                    for editor in editors:
                        expect(editor).to_have_count(1)
                        expect(editor).to_be_visible()
                    # Ensure the replacement semantics survive a render.
                    page.evaluate(
                        "() => new Promise(resolve => requestAnimationFrame("
                        "() => requestAnimationFrame(() => resolve(true))))"
                    )
                    expect(fields).to_have_count(3)
                    for editor in editors:
                        expect(editor).to_have_count(1)
                        expect(editor).to_be_visible()
                except AssertionError:
                    # Report only known fixture labels and visibility, never
                    # input values or account codes (including on failure).
                    print("Redemption editor diagnostics:", fields.evaluate_all(
                        """(nodes, labels) => nodes.slice(0, 12).map(e => ({
                            known: labels.filter(label =>
                                (e.getAttribute('aria-label') || '').startsWith(label)),
                            visible: !!(e.getBoundingClientRect().width &&
                                e.getBoundingClientRect().height),
                            disabled: e.disabled, readonly: e.readOnly
                        }))""",
                        [*labels, "Username", "Password", "Authenticator code"],
                    ), flush=True)
                    raise
                for index, value in enumerate(
                    (body["tenant"], body["token"], body["password"])
                ):
                    enter_field(page, editors[index], value, obscured=index > 0)
                with reply(page, origin, redeem_path, "POST") as result:
                    save.click()
                assert result.value.status == (503 if lost_redemption_reply else 204)
                assert result.value.request.post_data_json == body
                button("Sign in to this product").wait_for()
                if lost_redemption_reply:
                    require_visible_review(page, button("Sign in to this product"), (
                        "Password result unconfirmed. Sign in with the new password before requesting another code. Do not resubmit the same code.",
                    ))
                    assert not button("Save password").count()


            cycle(
                claim,
                lambda name, secret: sign_in(
                    page, origin, ROOT, tenant, secret, login, username=name
                ),
                lambda active: sign_out(page, origin, ROOT, active, login),
            )

        if browser:
            run_local(
                ROOT, (origin,), exercise, [200, 503, 200, 503 if lost_redemption_reply else 204,
                    200, 200, 503 if lost_redemption_reply else 204, 200, 200]
            )
        else:
            with Client(
                base_url=origin, trust_env=False, follow_redirects=False
            ) as initial_login_client:
                issued = initial_login_client.post(
                    ROOT + "/auth/login",
                    json=dict(tenant=tenant, username="operator", password=password),
                )
                assert issued.status_code == 200
            token = issued.json()["token"]
            active = client(token)
            result = active.get(listing)
            assert result.status_code == 200
            requested, expected = expectations(result.json())
            assert active.post(revoke, json=requested).status_code == 503
            committed = snapshot(restored)
            verify(token, requested, expected, committed)
            assert active.post(ROOT + "/auth/logout").status_code == 200
            assert login.resolve(token) is None

            def claim(body):
                assert unauthenticated().post(redeem_path, json=body).status_code == (
                    503 if lost_redemption_reply else 204
                )

            def signin(name, secret):
                result = unauthenticated().post(
                    auth_path + "/login",
                    json=dict(tenant=tenant, username=name, password=secret),
                )
                assert result.status_code == 200
                return result.json()["token"]

            def logout(active):
                assert client(active).post(auth_path + "/logout").status_code == 200

            cycle(claim, signin, logout)
        assert redemptions == [204, 204]
        for token in (linux, other):
            login.logout(token)
        assert before == snapshot(source)
    print(
        "Identity selective revocation, lost-reply check, invitation and recovery passed;",
        "compiled Chromium" if browser else "local HTTP",
        "committed redemption replies unavailable" if lost_redemption_reply else "normal redemption replies",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--http-only", action="store_true")
    parser.add_argument("--lost-redemption-reply", action="store_true")
    args = parser.parse_args()
    run(browser=not args.http_only, lost_redemption_reply=args.lost_redemption_reply)
