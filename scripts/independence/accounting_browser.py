"""Isolated HTTPS Accounting smoke test. Only generated identities and loopback servers."""

from base64 import urlsafe_b64encode
from contextlib import contextmanager
from hashlib import sha256
import subprocess
from pathlib import Path
from secrets import token_urlsafe
from socket import socket
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep, time
from unittest.mock import patch
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

import httpx
import jwt
import pyotp
import uvicorn
from fastapi import Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import sync_playwright

from ithute_shared.login import ProductLogin, initialize
from ithute_shared.login.oidc import Identity
from ithute_shared.login.lifecycle import Lifecycle, initialize as enable_codes
from ithute_shared.security.storage import factors
from ithute_shared.login.storage import sessions
from sqlalchemy import select
from ithute_shared.security import ProductSecurity, devices, initialize as controls
from scripts.regression import product_login as provider
from .measure_workflows import accounting_fixture
from .rehearse import disposable

AUTH = "/api/v1/accounting/auth"
SSO = AUTH + "/sso"
COMPANIES = "/api/v1/accounting/companies"
BUILD = Path(__file__).resolve().parents[2] / "products/accounting/frontend/build/web"


def bind_provider(app, issuer, origin):
    """Simulate an explicitly linked subject. No requests to an outside issuer."""
    outstanding = {}
    callback = origin + SSO + "/callback"

    @app.get("/oauth/authorize")
    def authorize(request: Request):
        params = request.query_params
        assert str(request.base_url) == issuer + "/"
        assert params["redirect_uri"] == callback
        assert params["code_challenge_method"] == "S256"
        assert params["client_id"] == "accounting"
        code = token_urlsafe(24)
        outstanding[code] = (params["code_challenge"], params["nonce"])
        return RedirectResponse(
            callback + "?" + urlencode(dict(code=code, state=params["state"])),
            status_code=303,
            headers={"Cache-Control": "no-store"},
        )

    def exchange(url, *, data, **options):
        assert url == issuer + "/oauth/token"
        assert data["redirect_uri"] == callback
        assert data["client_id"] == "accounting"
        challenge, nonce = outstanding.pop(data["code"])
        actual = urlsafe_b64encode(sha256(data["code_verifier"].encode()).digest())
        assert actual.decode().rstrip("=") == challenge
        claims = dict(
            sub=provider.user,
            iss=issuer,
            aud="accounting",
            token_use="id",
            iat=int(time()),
            exp=int(time()) + 180,
            nonce=nonce,
        )
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"id_token": jwt.encode(claims, provider.private, algorithm="RS256")},
        )

    return exchange


@contextmanager
def serve(engine):
    with TemporaryDirectory(prefix="acct-browser-") as work, socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        origin = f"https://127.0.0.1:{port}"
        issuer = f"https://localhost:{port}"
        cert, key = (str(Path(work) / name) for name in ("cert.pem", "key.pem"))
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-subj",
                "/CN=localhost",
                "-days",
                "1",
                "-keyout",
                key,
                "-out",
                cert,
            ],
            check=True,
            timeout=15,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        initialize(engine, "accounting")
        controls(engine, "accounting")
        tenant, other, subject = uuid4(), uuid4(), str(uuid4())
        seed = pyotp.random_base32()
        security = ProductSecurity("accounting", engine, secret=lambda *_: seed)
        login = ProductLogin(
            "accounting",
            engine,
            security=security,
            identity=Identity(issuer, "accounting", provider.public, origin),
        )
        original = token_urlsafe(24)
        login.provision(
            str(tenant),
            subject,
            "viewer",
            ["accounting.read"],
            external_id=provider.user,
            password=original,
        )
        app = accounting_fixture(login, tenant, other, subject)
        enable_codes(engine, "accounting")
        Lifecycle(login).install(app)
        exchange = bind_provider(app, issuer, origin)
        app.mount("/", StaticFiles(directory=BUILD, html=True))
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                host="127.0.0.1",
                port=port,
                ssl_certfile=cert,
                ssl_keyfile=key,
                access_log=False,
                log_config=None,
                proxy_headers=False,
                server_header=False,
                ws="none",
                timeout_graceful_shutdown=4,
            )
        )
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        with patch("ithute_shared.login.oidc.httpx.post", side_effect=exchange):
            worker.start()
            try:
                until = monotonic() + 10
                while not server.started:
                    if not worker.is_alive() or monotonic() >= until:
                        raise RuntimeError("Local HTTPS startup failed")
                    sleep(0.03)
                yield origin, issuer, str(tenant), lambda: security.enroll(
                    str(tenant), subject, "fixture"
                ), seed, login, subject, original
            finally:
                server.should_exit = True
                worker.join(timeout=10)
                if worker.is_alive():
                    raise RuntimeError("Local HTTPS shutdown failed")


def activate(page, label):
    """Use Flutter's accessible controls in the compiled app, without coordinate taps."""
    button = page.get_by_role("button", name=label, exact=True)
    placeholder = page.locator("flt-semantics-placeholder")
    button.or_(placeholder).first.wait_for(state="attached")
    if not button.count():
        placeholder.first.evaluate("(element) => element.click()")
    button.first.wait_for(state="visible")
    return button.first


def verify_challenge(login):
    """One short-lived handoff, no authenticated session and no device."""
    with login.engine.connect() as db:
        handoff = db.execute(select(sessions)).one()
        assert handoff.pending_until is not None
        assert int(time()) < handoff.pending_until <= int(time()) + 60
        assert not db.execute(
            select(sessions.c.account).where(sessions.c.pending_until.is_(None))
        ).first()
        assert not db.execute(select(devices.c.id)).first()
    assert login.resolve_digest(handoff.fingerprint) is None
    return handoff.fingerprint


def verify_session(login, tenant, pending):
    """Only the rotated session can resolve after a code challenge."""
    with login.engine.connect() as db:
        active = db.execute(select(sessions)).one()
        assert active.pending_until is None
        device = db.execute(select(devices)).one()
        assert device.account == active.account
        assert device.fingerprint == active.fingerprint
        assert device.method == "sso" and device.verified == int(pending is not None)
    if pending is not None:
        assert pending != active.fingerprint
        assert login.resolve_digest(pending) is None
    access = login.resolve_digest(active.fingerprint)
    assert access is not None and access.tenant == tenant
    return active.fingerprint


def verify_logout(login, previous):
    with login.engine.connect() as db:
        assert not db.execute(select(sessions.c.account)).first()
        assert not db.execute(select(devices.c.id)).first()
    assert login.resolve_digest(previous) is None


def enter_field(page, field, value, *, obscured):
    field.click()
    # The semantics node can be clickable one frame before Flutter
    # attaches its editing control. Wait for real focus, including
    # shadow roots, before typing. Never print the field or its value.
    ready = """expected => {
        let input = document.activeElement;
        while (input?.shadowRoot?.activeElement) {
            input = input.shadowRoot.activeElement;
        }
        return (input instanceof HTMLInputElement ||
                input instanceof HTMLTextAreaElement) &&
               !input.readOnly && !input.disabled &&
               input.value === expected;
    }"""

    def rendered():
        page.evaluate(
            "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true))))"
        )

    page.wait_for_function(ready, arg="")
    rendered()
    page.wait_for_function(ready, arg="")
    if obscured:
        # Flutter can replace the semantic field value with obscured text
        # on the next frame. Verify a single paste at the input boundary.
        # The handle retains only a boolean after the event.
        observed = page.evaluate_handle(
            """expected => {
            let input = document.activeElement;
            while (input?.shadowRoot?.activeElement) {
                input = input.shadowRoot.activeElement;
            }
            const result = {exact: false};
            input.addEventListener("input", event => {
                result.exact = event.data === expected && input.value === expected;
            }, {once: true, capture: true});
            return result;
        }""",
            value,
        )
        try:
            page.keyboard.insert_text(value)
            assert observed.evaluate("result => result.exact")
        finally:
            observed.dispose()
        rendered()
    else:
        page.keyboard.type(value, delay=35)
        page.wait_for_function(ready, arg=value)
        rendered()
        page.wait_for_function(ready, arg=value)


def fresh_factor(login, seed):
    """Use only a fresh authenticator period. Never reset replay protection."""
    with login.engine.connect() as db:
        last = db.scalars(select(factors.c.last_step)).one()
    now = time()
    wait = max((last + 1) * 30 - now, 0)
    if wait == 0 and 30 - now % 30 < 8:
        wait = 30 - now % 30
    if wait > 31:
        raise RuntimeError("Unexpected authenticator clock")
    if wait:
        sleep(wait + 0.5)
    return pyotp.TOTP(seed).now()


def verify_local(login, tenant, subject):
    with login.engine.connect() as db:
        row = db.execute(select(sessions)).one()
        assert row.pending_until is None and row.issuer is None
        device = db.execute(select(devices)).one()
        assert device.account == row.account and device.fingerprint == row.fingerprint
        assert device.method == "password" and device.verified == 1
    access = login.resolve_digest(row.fingerprint)
    assert access and access.tenant == tenant and access.subject == subject
    assert access.permissions == frozenset({"accounting.read"})
    return row.fingerprint


def lifecycle_smoke(page, origin, tenant, seed, login, subject, original):
    """Exercise actual Flutter forms with operator-issued disposable codes."""
    lifecycle = Lifecycle(login)
    redeem = AUTH + "/account/redeem"
    page.set_viewport_size({"width": 920, "height": 1100})

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def submit(name, path, expected):
        with page.expect_response(
            lambda r: r.url == origin + path and r.request.method == "POST"
        ) as result:
            button(name).click()
        assert result.value.status == expected

    def fill(values):
        fields = page.locator("flt-semantics input, flt-semantics textarea")
        fields.nth(3).wait_for(state="visible")
        assert fields.count() == len(values) == 4
        for index, value in enumerate(values):
            enter_field(page, fields.nth(index), value, obscured=index > 0)

    def claim(invitation, ticket, password):
        purpose = "register" if invitation else "recover"
        button("Use invitation" if invitation else "Use recovery code").click()
        action = "Accept invitation" if invitation else "Reset password"
        button(action).wait_for()
        fill((tenant, ticket, password, password))
        submit(action, redeem, 204)
        button("Sign in").wait_for()
        assert page.url == origin + "/"
        with login.engine.connect() as db:
            assert not db.execute(select(sessions.c.account)).first()
            assert not db.execute(select(devices.c.id)).first()
        # A second redemption must fail even with a different valid password.
        try:
            lifecycle.redeem(tenant, purpose, ticket, token_urlsafe(24))
        except ValueError:
            pass
        else:
            raise AssertionError("Account code replayed")

    invited = token_urlsafe(24)
    claim(True, lifecycle.invite(tenant, "newcomer"), invited)
    newcomer = login.local(tenant, "newcomer", invited)
    assert newcomer and login.resolve(newcomer["token"]).permissions == frozenset()
    login.logout(newcomer["token"])
    print("Compiled Accounting invitation passed without a grant or automatic session")

    # Leave a separate signed-in session outstanding before the reset.
    assert login.local(tenant, "viewer", original, code=fresh_factor(login, seed))
    previous = verify_local(login, tenant, subject)
    replacement = token_urlsafe(24)
    claim(False, lifecycle.recover(tenant, subject), replacement)
    verify_logout(login, previous)
    assert login.security.enrolled(tenant, subject)
    assert login.local(tenant, "viewer", replacement) is None
    factor = fresh_factor(login, seed)
    assert login.local(tenant, "viewer", original, code=factor) is None
    fill((tenant, "viewer", replacement, factor))
    with page.expect_response(
        lambda r: r.url == origin + COMPANIES and r.request.method == "GET"
    ) as directory:
        submit("Sign in", AUTH + "/login", 200)
    assert directory.value.status == 200
    assert [item["id"] for item in directory.value.json()] == [tenant]
    button("Sign out").wait_for()
    current = verify_local(login, tenant, subject)
    assert current != previous and login.resolve_digest(previous) is None
    assert page.evaluate(
        "() => ![localStorage, sessionStorage].some(store => JSON.stringify(store).includes('local.accounting.'))"
    )
    submit("Sign out", AUTH + "/logout", 200)
    verify_logout(login, current)
    button("Sign in").wait_for()
    print(
        "Compiled Accounting recovery passed revocation, MFA, company scope and sign-out"
    )


def smoke(page, origin, tenant, enroll, seed, login):
    def press(name):
        page.get_by_role("button", name=name, exact=True).click()

    def type_only_field(value, *, challenge=False):
        field = page.locator(
            'flt-semantics input, flt-semantics textarea, flt-semantics[role="textbox"], flt-semantics [role="textbox"]'
        ).first
        enter_field(page, field, value, obscured=challenge)

    def is_reply(path, method):
        return (
            lambda response: response.url == origin + path
            and response.request.method == method
        )

    for secured in (False, True):
        if secured:
            enroll()
        page.goto(origin)
        activate(page, "Sign in with Ithute Identity").click()
        page.get_by_role("button", name="Continue to Identity", exact=True).wait_for()
        type_only_field(tenant)
        with page.expect_response(is_reply(SSO + "/finish", "POST")) as reply:
            with page.expect_response(is_reply(AUTH + "/methods", "GET")) as methods:
                press("Continue to Identity")
            assert methods.value.status == 200
        assert reply.value.status == (401 if secured else 200)
        pending = None
        if secured:
            activate(page, "Verify code")
            assert reply.value.json() == {"mfa_required": True}
            pending = verify_challenge(login)
            remaining = 30 - time() % 30
            if remaining < 5:
                sleep(remaining + 0.5)
            factor = pyotp.TOTP(seed).now()
            type_only_field(factor, challenge=True)
            with page.expect_response(is_reply(SSO + "/finish", "POST")) as verified:
                press("Verify code")
            assert verified.value.request.header_value("x-product-otp") == factor
            assert verified.value.status == 200
        activate(page, "Sign out")
        # A second company exists in the fixture. The issued session is local to one.
        page.locator("flt-semantics").filter(has_text=tenant).first.or_(
            page.locator('flt-semantics[aria-label*="' + tenant + '"]').first
        ).first.wait_for(state="attached")
        previous = verify_session(login, tenant, pending)
        assert page.url == origin + "/"
        assert (
            page.evaluate("sessionStorage.getItem('ithute.accounting.pending-company')")
            is None
        )
        assert page.evaluate(
            "() => ![localStorage, sessionStorage].some(store => JSON.stringify(store).includes('local.accounting.'))"
        )
        # Replaying the finish request cannot create a second session.
        assert (
            page.evaluate(
                "async path => (await fetch(path,{method:'POST'})).status",
                SSO + "/finish",
            )
            == 401
        )
        with page.expect_response(is_reply(AUTH + "/logout", "POST")) as logout:
            press("Sign out")
        assert logout.value.status == 200
        verify_logout(login, previous)
        page.get_by_role("button", name="Sign in", exact=True).wait_for()
        print("Compiled Accounting browser redirect and logout passed", secured)


def run():
    with disposable() as (fresh, _):
        engine = fresh("accounting_browser")
        try:
            with serve(engine) as (
                origin,
                issuer,
                tenant,
                enroll,
                seed,
                login,
                subject,
                original,
            ), sync_playwright() as driver:
                browser = driver.chromium.launch(
                    args=[
                        "--disable-background-networking",
                        "--no-proxy-server",
                        "--host-resolver-rules=MAP localhost 127.0.0.1, MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                    ]
                )
                try:
                    context = browser.new_context(
                        ignore_https_errors=True, service_workers="block"
                    )

                    def local(route):
                        url = urlsplit(route.request.url)
                        if url.scheme == "https" and "https://" + url.netloc in {
                            origin,
                            issuer,
                        }:
                            route.continue_()
                        else:
                            route.abort()

                    context.route("**/*", local)
                    page = context.new_page()
                    page.set_default_timeout(15000)
                    sequence = []

                    def capture(response):
                        path = urlsplit(response.url).path
                        if path.startswith(("/api/v1/accounting/", "/oauth/")):
                            sequence.append((path, response.status))

                    page.on("response", capture)
                    try:
                        smoke(page, origin, tenant, enroll, seed, login)
                        assert sequence.count((AUTH + "/methods", 200)) == 2
                        assert sequence.count((SSO + "/start", 303)) == 2
                        assert sequence.count((SSO + "/callback", 303)) == 2
                        assert sequence.count((COMPANIES, 200)) == 2
                        assert sequence.count((AUTH + "/logout", 200)) == 2
                        lifecycle_smoke(
                            page, origin, tenant, seed, login, subject, original
                        )
                        assert sequence.count((AUTH + "/account/redeem", 204)) == 2
                        assert sequence.count((AUTH + "/login", 200)) == 1
                        assert sequence.count((COMPANIES, 200)) == 3
                        assert sequence.count((AUTH + "/logout", 200)) == 3
                    finally:
                        # Never print request parameters, tokens or response bodies.
                        print("Synthetic requests", sequence)
                        if not page.is_closed():
                            print(
                                "Accessible control counts",
                                page.get_by_role("button").count(),
                                page.locator(
                                    "flt-semantics input, flt-semantics textarea"
                                ).count(),
                            )
                finally:
                    browser.close()
        finally:
            engine.dispose()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    run()
