"""Verify the Office callback in actual compiled Chromium using a loopback issuer.

All identities, keys, passwords, documents and database services are disposable.
The issuer token exchange is simulated, not proof of external provider acceptance.
"""
from base64 import urlsafe_b64encode
from hashlib import sha256
from pathlib import Path
from secrets import token_hex, token_urlsafe
from socket import socket
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep, time
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlencode, urlsplit
from uuid import uuid4
import subprocess

import httpx
import jwt
import pyotp
import uvicorn
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import sync_playwright
from sqlalchemy import MetaData, select
from sqlalchemy.orm import sessionmaker

from ithute_office import create_app
from ithute_office.cloud import VersionStore, endpoints, register_versions
from ithute_shared.login import ProductLogin, initialize
from ithute_shared.login.oidc import Identity
from ithute_shared.login.lifecycle import Lifecycle, initialize as enable_codes
from ithute_shared.login.storage import sessions
from ithute_shared.security import ProductSecurity, initialize as controls
from .browser_controls import (activate, enter_field, reply, require_visible_review,
                               verify_compiled_fonts, track_compiled_fonts)
from .rehearse import disposable

ROOT = '/api/v1/office'
AUTH = ROOT + '/auth'
SSO = AUTH + '/sso'
BUILD = Path(__file__).resolve().parents[2] / 'products/office/frontend/build/web'


def exercise(engine, secured):
    private = generate_private_key(public_exponent=65537, key_size=2048)
    public = private.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode()
    tenant, subject, external, owner = str(uuid4()), str(uuid4()), str(uuid4()), token_hex(32)
    password, seed = token_urlsafe(24), pyotp.random_base32()
    initialize(engine, 'office')
    enable_codes(engine, 'office')
    security = None
    if secured:
        controls(engine, 'office')
        security = ProductSecurity('office', engine, secret=lambda *_: seed)
    table = register_versions(MetaData())
    table.create(engine)
    cipher = Fernet(Fernet.generate_key())
    store = VersionStore(table, lambda value: cipher.encrypt(value.encode()).decode(),
                         lambda value: cipher.decrypt(value.encode()).decode())

    def session():
        with sessionmaker(engine)() as db:
            yield db

    cloud = SimpleNamespace(get_db=session, store=store,
        routes=lambda prefix, resolve: endpoints(prefix, resolve, get_db=session, store=store))
    with TemporaryDirectory(prefix='office-sso-') as work, socket() as listener:
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
        origin, issuer = f'https://127.0.0.1:{port}', f'https://localhost:{port}'
        cert, key = (str(Path(work) / name) for name in ('cert.pem', 'key.pem'))
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
            '-subj', '/CN=localhost', '-days', '1', '-keyout', key, '-out', cert],
            check=True, timeout=15, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        login = ProductLogin('office', engine, security=security,
                             identity=Identity(issuer, 'office', public, origin))
        login.provision(tenant, subject, 'operator', ['office.documents'],
                        external_id=external, password=password)
        if secured:
            security.enroll(tenant, subject, 'fixture')
        app = create_app(login=login, cloud=cloud,
            owner=lambda t, s: ('fixture@example.invalid', owner) if (t, s) == (tenant, subject) else None,
            standalone_documents=True)
        lifecycle = Lifecycle(login)
        lifecycle.install(app)
        outstanding = {}
        callback = origin + SSO + '/callback'

        @app.get('/oauth/authorize')
        def authorize(request: Request):
            params = request.query_params
            assert str(request.base_url) == issuer + '/'
            assert params['redirect_uri'] == callback and params['client_id'] == 'office'
            assert params['code_challenge_method'] == 'S256'
            code = token_urlsafe(24)
            outstanding[code] = params['code_challenge'], params['nonce']
            return RedirectResponse(callback + '?' + urlencode(dict(code=code, state=params['state'])), 303,
                                    headers={'Cache-Control': 'no-store'})

        def exchange(url, *, data, **options):
            assert url == issuer + '/oauth/token' and data['redirect_uri'] == callback
            assert data['client_id'] == 'office'
            challenge, nonce = outstanding.pop(data['code'])
            assert urlsafe_b64encode(sha256(data['code_verifier'].encode()).digest()).decode().rstrip('=') == challenge
            claims = dict(sub=external, iss=issuer, aud='office', token_use='id',
                          iat=int(time()), exp=int(time()) + 180, nonce=nonce)
            return httpx.Response(200, request=httpx.Request('POST', url),
                                  json={'id_token': jwt.encode(claims, private, algorithm='RS256')})

        app.mount('/', StaticFiles(directory=BUILD, html=True))
        server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port,
            ssl_certfile=cert, ssl_keyfile=key, access_log=False, log_config=None,
            proxy_headers=False, server_header=False, ws='none', timeout_graceful_shutdown=4))
        worker = Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        with patch('ithute_shared.login.oidc.httpx.post', side_effect=exchange):
            worker.start()
            try:
                until = monotonic() + 10
                while not server.started:
                    if not worker.is_alive() or monotonic() >= until:
                        raise RuntimeError('Loopback HTTPS startup failed')
                    sleep(.03)
                drive(origin, issuer, tenant, subject, owner, login, seed, secured, password, lifecycle)
                assert not outstanding
            finally:
                server.should_exit = True
                worker.join(timeout=10)
                if worker.is_alive():
                    raise RuntimeError('Loopback HTTPS shutdown failed')


def drive(origin, issuer, tenant, subject, owner, login, seed, secured, password, lifecycle):
    with sync_playwright() as driver:
        browser = driver.chromium.launch(args=['--disable-background-networking', '--no-proxy-server',
            '--host-resolver-rules=MAP localhost 127.0.0.1, MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
        try:
            context = browser.new_context(ignore_https_errors=True, service_workers='block')
            def local(route):
                url = urlsplit(route.request.url)
                if url.scheme == 'https' and 'https://' + url.netloc in (origin, issuer):
                    route.continue_()
                else:
                    route.abort()
            context.route('**/*', local)
            page = context.new_page()
            page.set_default_timeout(15000)
            check_fonts = track_compiled_fonts(page, origin)
            counts = []
            page.on('response', lambda response: counts.append((urlsplit(response.url).path, response.status))
                if urlsplit(response.url).path.startswith((ROOT + '/', '/oauth/')) else None)
            # A callback for another product must not opt this offline editor in.
            page.goto(origin + '/?ithute_login=accounting')
            activate(page, 'Sign in to private Office').wait_for()
            assert not counts
            # This product's marker alone does not establish a session.
            with reply(page, origin, SSO + '/finish', 'POST') as rejected:
                page.goto(origin + '/?ithute_login=office')
            assert rejected.value.status == 401
            activate(page, 'Sign in to this product').wait_for()
            with login.engine.connect() as db:
                assert not db.execute(select(sessions)).first()
            # Normal offline start, opt in once, return automatically from the real redirect.
            page.goto(origin)
            activate(page, 'Sign in to private Office').click()
            with reply(page, origin, AUTH + '/methods', 'GET') as methods:
                activate(page, 'Sign in to this product').click()
            assert methods.value.status == 200 and methods.value.json()['sso'] is True
            fields = page.locator('flt-semantics input, flt-semantics textarea')
            enter_field(page, fields.first, tenant, obscured=False)
            with reply(page, origin, SSO + '/finish', 'POST') as finish:
                activate(page, 'Continue with Ithute Identity').click()
            assert finish.value.status == (401 if secured else 200)
            last_factor = None
            if secured:
                assert finish.value.json() == {'mfa_required': True}
                activate(page, 'Verify code').wait_for()
                remaining = 30 - time() % 30
                if remaining < 5:
                    sleep(remaining + .5)
                last_factor = pyotp.TOTP(seed).now()
                enter_field(page, fields.first, last_factor, obscured=True)
                with reply(page, origin, SSO + '/finish', 'POST') as verified:
                    activate(page, 'Verify code').click()
                assert verified.value.status == 200
                token = verified.value.json()['token']
            else:
                token = finish.value.json()['token']
            grant = login.resolve(token)
            assert grant and grant.tenant == tenant and grant.subject == subject
            assert grant.permissions and 'office.documents' in grant.permissions
            endpoint = f'{ROOT}/tenants/{tenant}/documents'
            with page.expect_response(lambda r: r.url.startswith(origin + endpoint + '?') and r.request.method == 'GET') as documents:
                activate(page, 'Word cloud files').click()
            assert documents.value.status == 200
            listing = documents.value.json()
            assert listing['tenant'] == tenant and listing['scope'] == owner and listing['kind'] == 'docx'
            # The callback handoff is single-use; no second authenticated session.
            assert counts.count((SSO + '/start', 303)) == 1
            assert counts.count((SSO + '/callback', 303)) == 1
            assert counts.count((ROOT + '/session', 200)) == 1
            assert page.evaluate("async path => (await fetch(path,{method:'POST'})).status", SSO + '/finish') == 401
            activate(page, 'Back').click()
            activate(page, 'Sign out').click()
            with reply(page, origin, AUTH + '/logout', 'POST') as logout:
                activate(page, 'Confirm sign out').click()
            assert logout.value.status == 200 and login.resolve(token) is None
            lifecycle_smoke(page, origin, tenant, subject, owner, login, seed, secured, password, lifecycle, last_factor)
            activate(page, 'Use Office offline').click()
            activate(page, 'Sign in to private Office').wait_for()
            check_fonts()
            print('Compiled Office opt-in callback and exact private owner, replay rejection, sign-out, offline return:',
                  'with enrolled security' if secured else 'without security', flush=True)
        finally:
            browser.close()


def lifecycle_smoke(page, origin, tenant, subject, owner, login, seed, secured, password, lifecycle, last_factor):
    """Local invitation and recovery are explicitly enabled by the fixture operator."""
    page.set_viewport_size({'width': 920, 'height': 1100})
    fields = page.locator('flt-semantics input, flt-semantics textarea')
    redeem_path = AUTH + '/account/redeem'

    def fill(values):
        fields.nth(len(values) - 1).wait_for(state='visible')
        for index, value in enumerate(values):
            enter_field(page, fields.nth(index), value, obscured=index > 0)

    def fresh_factor():
        nonlocal last_factor
        if not secured:
            return None
        totp = pyotp.TOTP(seed)
        until = monotonic() + 40
        while (current := totp.now()) == last_factor or 30 - time() % 30 < 8:
            if monotonic() > until:
                raise RuntimeError('Fresh synthetic authenticator code unavailable')
            sleep(.5)
        last_factor = current
        return current

    def claim(purpose, ticket, new_password):
        activate(page, 'Sign in to this product').click()
        activate(page, 'Use invitation' if purpose == 'register' else 'Use recovery code').click()
        require_visible_review(page, activate(page, 'Save password'),
                               ['Accept invitation' if purpose == 'register' else 'Reset password'])
        fields.nth(2).wait_for(state='visible')
        fill((tenant, ticket, new_password))
        with reply(page, origin, redeem_path, 'POST') as redeemed:
            activate(page, 'Save password').click()
        assert redeemed.value.status == 204
        activate(page, 'Sign in to this product').wait_for()
        try:
            lifecycle.redeem(tenant, purpose, ticket, token_urlsafe(24))
        except ValueError:
            pass
        else:
            raise AssertionError('Synthetic code replay was accepted')

    invited = token_urlsafe(24)
    claim('register', lifecycle.invite(tenant, 'newcomer'), invited)
    newcomer = login.local(tenant, 'newcomer', invited)
    assert newcomer and login.resolve(newcomer['token']).permissions == frozenset()
    denied = page.request.get(origin + f'{ROOT}/tenants/{tenant}/documents?action=list&kind=docx',
                              headers={'Authorization': 'Bearer ' + newcomer['token']})
    assert denied.status == 403
    login.logout(newcomer['token'])
    previous = login.local(tenant, 'operator', password, code=fresh_factor())
    assert previous and login.resolve(previous['token']).subject == subject
    replacement = token_urlsafe(24)
    claim('recover', lifecycle.recover(tenant, subject), replacement)
    assert login.resolve(previous['token']) is None
    if secured:
        assert login.security.enrolled(tenant, subject)
    factor = fresh_factor()
    assert login.local(tenant, 'operator', password, code=factor) is None
    activate(page, 'Sign in to this product').click()
    # Login has tenant and username in plaintext, password and optional OTP obscured.
    values = (tenant, 'operator', replacement) + ((factor,) if secured else ())
    fields.nth(len(values) - 1).wait_for(state='visible')
    for index, value in enumerate(values):
        enter_field(page, fields.nth(index), value, obscured=index >= 2)
    with reply(page, origin, ROOT + '/session', 'GET') as session:
        with reply(page, origin, AUTH + '/login', 'POST') as signin:
            activate(page, 'Sign in').click()
    assert signin.value.status == 200 and session.value.status == 200
    token = signin.value.json()['token']
    grant = login.resolve(token)
    assert grant and grant.tenant == tenant and grant.subject == subject
    assert grant.permissions == frozenset({'office.documents'})
    endpoint = f'{ROOT}/tenants/{tenant}/documents'
    with page.expect_response(lambda r: r.url.startswith(origin + endpoint + '?') and r.request.method == 'GET') as loaded:
        activate(page, 'Word cloud files').click()
    assert loaded.value.status == 200 and loaded.value.json()['scope'] == owner
    activate(page, 'Back').click()
    activate(page, 'Sign out').click()
    with reply(page, origin, AUTH + '/logout', 'POST') as logout:
        activate(page, 'Confirm sign out').click()
    assert logout.value.status == 200 and login.resolve(token) is None
    print('Compiled Office invitation, recovery, revoked old session and same owner local login:',
          'with enrolled security' if secured else 'without security', flush=True)


if __name__ == '__main__':
    verify_compiled_fonts(BUILD)
    with disposable() as (fresh, _):
        for secured in (False, True):
            engine = fresh('office_sso_secured' if secured else 'office_sso_local')
            try:
                exercise(engine, secured)
            finally:
                engine.dispose()
