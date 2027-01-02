"""Only synthetic accounts, ephemeral signing keys and disposable loopback storage."""

from base64 import urlsafe_b64encode
from hashlib import sha256
from importlib import import_module
import os
from pathlib import Path
import sys
from time import time
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs
from uuid import UUID, uuid4
import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.schema import CreateSchema
from ithute_shared.login import initialize
from ithute_shared.login.notices import ProductInbox
from ithute_shared.settings import ProductSettings
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login.storage import metadata, deployment
from ithute_shared.login.oidc import Identity
from ithute_shared.login.organisations import Organisations
from ithute_shared.login.upgrades import apply as upgrade_login, plan as plan_login

ROOT = Path(__file__).resolve().parents[2]
PRODUCTS = sorted(p.parent.name for p in (ROOT / "products").glob("*/backend"))
sys.path[:0] = [str(ROOT / "products" / name / "backend/src") for name in PRODUCTS]
origin = "https://product.example"
issuer = "https://identity.example"
user = str(uuid4())
tenant = str(uuid4())
local = "local-only"
private = generate_private_key(public_exponent=65537, key_size=2048)
public = (
    private.public_key()
    .public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    .decode()
)


def authenticate(client, product, *, factor=None, offline=False, **changes):
    base = "/api/v1/" + product + "/auth/sso"
    start = client.get(base + "/start", params={"tenant": tenant})
    url = urlsplit(start.headers["location"])
    params = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert url.path == "/oauth/authorize" and params["client_id"] == product

    def exchange(url, *, data, **kwargs):
        assert url == issuer + "/oauth/token"
        assert (
            params["redirect_uri"]
            == data["redirect_uri"]
            == origin + base + "/callback"
        )
        assert (
            urlsafe_b64encode(sha256(data["code_verifier"].encode()).digest())
            .decode()
            .rstrip("=")
            == params["code_challenge"]
        )
        if offline:
            raise httpx.ConnectTimeout("Simulated provider outage")
        claims = dict(
            iss=issuer,
            sub=user,
            aud=product,
            token_use="id",
            iat=int(time()),
            exp=int(time()) + 90,
            nonce=params["nonce"],
            is_platform_admin=True,
            email="person@example.org",
        )
        claims.update(changes)
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"id_token": jwt.encode(claims, private, algorithm="RS256")},
        )

    query = {"code": "fixture", "state": params["state"]}
    with patch("ithute_shared.login.oidc.httpx.post", side_effect=exchange) as mocked:
        with TestClient(client.app, base_url=origin) as other:
            assert other.get(base + "/callback", params=query).status_code == 401
        callback = client.get(base + "/callback", params=query)
        assert client.get(base + "/callback", params=query).status_code == 401
        assert mocked.call_count == 1
    if changes or offline:
        assert callback.status_code == 401
        return
    assert callback.status_code == 303
    assert (
        client.post(
            base + "/finish", headers={"Origin": "https://wrong.example"}
        ).status_code
        == 401
    )
    response = client.post(base + "/finish", headers={"Origin": origin})
    if factor:
        import pyotp

        assert response.status_code == 401 and response.json() == {"mfa_required": True}
        now = int(time())
        with patch("ithute_shared.security.time", return_value=now):
            response = client.post(
                base + "/finish",
                headers={"Origin": origin, "X-Product-OTP": pyotp.TOTP(factor).at(now)},
            )
    assert response.status_code == 200, response.text
    assert client.post(base + "/finish", headers={"Origin": origin}).status_code == 401
    return response.json()["token"]


def native(name, login):
    if name == "accounting":
        from ithute_accounting.configuration.settings import load, Access
        from ithute_accounting import create_app

        settings = load({})
        company = settings.catalog.companies[0].model_copy(update={"id": UUID(tenant)})
        settings = settings.model_copy(
            update={
                "catalog": settings.catalog.model_copy(
                    update={"companies": (company,)}
                ),
                "access": Access(
                    members=[
                        dict(
                            subject=local,
                            token_sha256=sha256(b"x" * 40).hexdigest(),
                            grants=[dict(company_id=tenant, role="viewer")],
                        )
                    ]
                ),
            }
        )
        return create_app(settings, login=login)
    if name == "office":
        from ithute_office import create_app

        class Cloud:
            def routes(self, prefix, resolve):
                from fastapi import APIRouter, Depends

                router = APIRouter(prefix=prefix)

                @router.get("/owner")
                def owner(binding=Depends(resolve)):
                    return binding[1]

                return router

        return create_app(
            login=login,
            cloud=Cloud(),
            owner=lambda t, s: ("test@example.org", s) if t == tenant else None,
        )
    from ithute_imail.identity.exchange import install_exchange
    from ithute_imail.identity.sessions import Sessions

    app = FastAPI()
    hosted = SimpleNamespace(
        _session_key=lambda x: x,
        create_session=lambda *args: "cookie",
        session_credentials=lambda token: ("test@example.org", "synthetic"),
        delete_session=lambda _: None,
    )
    owner = SimpleNamespace(id=local, tenant_id=tenant, stamp=lambda: "epoch")
    state = {}
    redis = SimpleNamespace(
        ttl=lambda _: 60,
        set=lambda k, v, ex: state.update({k: v}),
        get=state.get,
        delete=lambda key: state.pop(key, None),
    )
    sessions = Sessions(hosted, SimpleNamespace(active=lambda address: owner), redis)
    install_exchange(
        app, sessions, login, lambda t, s: ("test@example.org", "synthetic")
    )
    app.state.sessions = sessions
    return app


def mount_private_services(app, login, inbox, engine):
    from ithute_shared.documents import ProductDocuments, metadata as files, owner
    from ithute_shared.reports import document_summary, inbox_summary, install

    product = login.product
    schema = "fixture_files_" + product
    storage = engine.execution_options(
        schema_translate_map={"product_documents": schema}
    )
    with storage.begin() as db:
        db.execute(CreateSchema(schema))
        files.create_all(db, checkfirst=False)
        db.execute(owner.insert().values(product=product))
    # Synthetic object vault. Bytes never leave this process.
    vault = {}

    def seal(context, body):
        handle = uuid4().bytes
        vault[(context, handle)] = body
        return handle

    documents = ProductDocuments(
        storage,
        product,
        seal=seal,
        unseal=lambda context, key: vault.get((context, key)),
        max_bytes=4096,
        quota_bytes=8192,
    )
    documents.install(app)
    install(
        app,
        "documents",
        document_summary(documents),
        permissions=[product + ".files.read"],
    )
    install(app, "inbox", inbox_summary(inbox), permissions=[product + ".inbox.read"])
    login.provision(
        tenant,
        "workspace",
        "workspace@example.org",
        [
            product + suffix
            for suffix in (
                ".reports.read",
                ".files.read",
                ".files.write",
                ".inbox.read",
            )
        ],
        password="workspace fixture password",
    )
    inbox.post(tenant, "workspace", "setup", "First notice", "Test message")


def verify_private_services(client, login, other_tenant):
    grant = login.local(tenant, "workspace@example.org", "workspace fixture password")
    headers = {"Authorization": "Bearer " + grant["token"]}
    base = "/api/v1/" + login.product + "/tenants/"
    path = base + tenant + "/private-files/" + str(uuid4())
    put = {**headers, "Content-Type": "application/octet-stream", "If-None-Match": "*"}
    assert client.put(path, content=b"local fixture", headers=put).status_code == 201
    assert client.put(path, content=b"stale", headers=put).status_code == 412
    assert client.get(path, headers=headers).content == b"local fixture"
    assert (
        client.get(path.replace(tenant, other_tenant), headers=headers).status_code
        == 403
    )
    report = base + tenant + "/reports/"
    assert (
        client.get(report + "documents", headers=headers).json()["metrics"]["documents"]
        == 1
    )
    assert (
        client.get(report + "inbox", headers=headers).json()["metrics"]["unread"] == 1
    )
    assert (
        "stored_bytes,13" in client.get(report + "documents.csv", headers=headers).text
    )
    assert (
        client.get(base + other_tenant + "/reports/inbox", headers=headers).status_code
        == 403
    )
    login.logout(grant["token"])
    assert client.get(path, headers=headers).status_code == 401


def verify_workers(engine, product, tenant):
    import asyncio
    from concurrent.futures import ThreadPoolExecutor

    from ithute_shared.integrations import Event, Integrations, Receipt, Result
    from ithute_shared.workers import Worker, metadata as workers, owner, jobs
    from sqlalchemy import select

    schema = "fixture_workers_" + product
    storage = engine.execution_options(schema_translate_map={"product_workers": schema})
    with storage.begin() as db:
        db.execute(CreateSchema(schema))
        workers.create_all(db, checkfirst=False)
        db.execute(owner.insert().values(product=product))

    routes = Integrations(product, timeout=1)
    event = Event(product, tenant, "fixture", "notice.created", uuid4())
    seen = set()

    async def receive(item):
        assert item == event
        seen.add(item)
        return Receipt(item, Result.ACCEPTED)

    routes.register(tenant, "fixture", "notice.created", receive)
    now = 100
    worker = Worker(storage, routes, attempts=3, lease_seconds=5, clock=lambda: now)
    with ThreadPoolExecutor(max_workers=2) as pool:
        created = list(pool.map(worker.enqueue, (event, event)))
        assert sum(created) == 1
        claimed = list(pool.map(lambda _: worker.claim(), range(2)))
        assert claimed.count(None) == 1
    stale = next(item for item in claimed if item is not None)
    now += 5
    assert asyncio.run(worker.run_once())
    assert not worker.finish(stale, Result.ACCEPTED)
    assert seen == {event}
    with storage.connect() as db:
        assert db.execute(select(jobs.c.state)).scalar_one() == "done"
    assert not worker.enqueue(event)
    assert not worker.claim()


def run(secured=False):
    database = "guard_login_tmp" if secured else "login_tmp"
    port = int(os.environ["PGPORT"])
    engine = create_engine(
        f"postgresql+psycopg://postgres@127.0.0.1:{port}/{database}",
        hide_parameters=True,
    )
    assert len(PRODUCTS) == 14
    clients = {}
    tokens = {}
    controls = {}
    registries = {}
    logins = {}
    other_tenant = str(uuid4())
    for i, product in enumerate(PRODUCTS):
        if not i:
            initialize(engine, product)
            db = engine
        else:
            schema = "fixture_" + product
            db = engine.execution_options(
                schema_translate_map={"product_login": schema}
            )
            with db.begin() as conn:
                conn.execute(CreateSchema(schema))
                metadata.create_all(conn)
                conn.execute(deployment.insert().values(product=product))
        security = None
        if secured:
            from ithute_shared.security import (
                ProductSecurity,
                initialize as install_security,
            )
            import pyotp

            seed = pyotp.random_base32()
            install_security(db, product)
            security = ProductSecurity(product, db, secret=lambda *_, value=seed: value)
            controls[product] = (security, seed)
        requested = (
            "account_tickets",
            "organisations",
            "notice_preferences",
            "notices",
        )
        with db.connect() as connection:
            with connection.begin() as trial:
                assert upgrade_login(connection, product, requested) == requested
                trial.rollback()
            with connection.begin():
                assert plan_login(connection, product, requested) == requested
                assert upgrade_login(connection, product, requested) == requested
            with connection.begin():
                assert upgrade_login(connection, product, requested) == ()
        registry = Organisations(db, product)
        registry.create(tenant, "First fixture")
        registry.create(other_tenant, "Second fixture")
        registries[product] = registry
        prefix = f"ITHUTE_{product.upper()}_PRODUCT_"
        settings = ProductSettings.load(
            product,
            {
                prefix + "SECURITY": "true" if secured else "false",
                prefix + "SESSION_SECONDS": str(1200 + i),
                prefix + "TICKET_SECONDS": str(600 + i),
                prefix + "SSO": "true",
                prefix + "ORGANISATIONS": "true",
                prefix + "ACCOUNT_TICKETS": "true",
                "ITHUTE_UNRELATED_PRODUCT_SESSION_SECONDS": "invalid",
            },
        )
        login = settings.login(
            db,
            security=security,
            organisations=registry,
            identity=Identity(issuer, product, public, origin),
        )
        logins[product] = login
        rights = {
            "accounting": "accounting.read",
            "office": "office.documents",
            "imail": "imail.mailbox",
        }
        permission = rights.get(product, product + ".read")
        login.provision(
            tenant,
            local,
            "person@example.org",
            [permission],
            password="test password only",
            external_id=user,
        )
        app = (
            native(product, login)
            if product in rights
            else import_module("ithute_" + product).create_app(verify=login)
        )
        lifecycle = settings.install_accounts(app, login)
        assert login.ttl == 1200 + i and lifecycle.lifetime == 600 + i
        bundle = {item: [item + ".usage"] for item in PRODUCTS}
        policy = ProductLicenses(
            product,
            {"suite": bundle, "single": {product: ["local"]}},
            [
                Subscription(tenant, "suite", "active", 0, int(time()) + 3600),
                Subscription(other_tenant, "single", "trialing", 0, int(time()) + 3600),
            ],
        )
        policy.install(app)
        inbox = ProductInbox(login)
        inbox.install(app)
        verify_workers(engine, product, tenant)
        mount_private_services(app, login, inbox, engine)
        notice = inbox.post(tenant, local, "fixture", "Ready", "Local only")
        assert inbox.post(tenant, local, "fixture", "Ready", "Local only") == notice
        assert policy.features(other_tenant) == {"local"}
        client = TestClient(app, base_url=origin, follow_redirects=False)
        clients[product] = client
        verify_private_services(client, login, other_tenant)
        base = "/api/v1/" + product
        endpoint = base + "/auth/account/redeem"
        name = "new@example.org"
        payload = dict(
            tenant=tenant,
            purpose="register",
            token=lifecycle.invite(tenant, name),
            password="test account secret",
        )
        assert client.post(endpoint, json=payload).status_code == 204
        assert client.post(endpoint, json=payload).status_code == 400
        account = login.local(tenant, name, payload["password"])
        session = login.resolve(account["token"])
        assert not session.permissions
        if secured:
            security.enroll(tenant, session.subject, "fixture")
        payload.update(
            purpose="recover",
            token=lifecycle.recover(tenant, session.subject),
            password="replacement test password",
        )
        assert client.post(endpoint, json=payload).status_code == 204
        assert client.post(endpoint, json=payload).status_code == 400
        assert login.resolve(account["token"]) is None
        if secured:
            assert security.enrolled(tenant, session.subject)
            assert login.local(tenant, name, payload["password"]) is None
        else:
            assert login.local(tenant, name, payload["password"])
        issued = client.post(
            base + "/auth/login",
            json=dict(
                tenant=tenant,
                username="person@example.org",
                password="test password only",
            ),
        )
        assert issued.status_code == 200, issued.text
        tokens[product] = issued.json()["token"]
        authenticate(client, product, offline=True)
        existing = client.get(
            base + "/session", headers={"Authorization": "Bearer " + tokens[product]}
        )
        assert existing.status_code == 200 and existing.json()["subject"] == local
        assert login.resolve(tokens[product]).tenant == tenant
        if not i:
            for changes in [
                dict(iss=origin),
                dict(sub=str(uuid4())),
                dict(aud="wrong"),
                dict(nonce="wrong"),
                dict(token_use="access"),
                dict(exp=1),
            ]:
                authenticate(client, product, **changes)
        sso = authenticate(client, product)
        headers = {"Authorization": "Bearer " + sso}
        grant = client.get(base + "/session", headers=headers).json()
        assert (
            grant["subject"] == local
            and grant["permissions"] == [permission]
            and grant["tenant"] == tenant
        )
        # A verified central logout reaches only the matching product binding.
        assert not login.revoke_federated(other_tenant, issuer, user)
        assert not login.revoke_federated(tenant, origin, user)
        assert not login.revoke_federated(tenant, issuer, str(uuid4()))
        assert login.resolve(sso) is not None
        pending = login.federated(tenant, issuer, user, int(time()) + 300)
        assert pending
        assert login.revoke_federated(tenant, issuer, user)
        assert not login.revoke_federated(tenant, issuer, user)
        assert login.resolve(sso) is None
        assert login.resolve(tokens[product]).permissions == frozenset({permission})
        assert client.get(base + "/session", headers=headers).status_code == 401
        sso = authenticate(client, product)
        headers = {"Authorization": "Bearer " + sso}
        assert client.get(base + "/session", headers=headers).headers["X-Ithute-Inbox"] == "v1"
        inbox_path = base + "/tenants/" + tenant + "/inbox"
        messages = client.get(inbox_path, headers=headers).json()["items"]
        assert [item["id"] for item in messages] == [notice]
        assert (
            client.post(
                inbox_path + "/" + notice + "/read", headers=headers
            ).status_code
            == 200
        )
        assert (
            client.get(
                base + "/tenants/" + other_tenant + "/inbox", headers=headers
            ).status_code
            == 403
        )
        # Use real product-local PostgreSQL notices. No external delivery.
        expected_notices = {notice}
        for index in range(50):
            expected_notices.add(
                inbox.post(tenant, local, f"page-{index}", "Ready", "Local only")
            )
        assert len(expected_notices) == 51 and None not in expected_notices
        newest = client.get(inbox_path, headers=headers).json()
        assert newest["more"] and len(newest["items"]) == 50
        cursor = newest["items"][-1]["id"]
        older = client.get(inbox_path, params={"before": cursor}, headers=headers)
        assert older.status_code == 200 and "no-store" in older.headers["cache-control"]
        assert not older.json()["more"] and len(older.json()["items"]) == 1
        assert {item["id"] for item in newest["items"] + older.json()["items"]} == expected_notices
        assert client.get(
            base + "/tenants/" + other_tenant + "/inbox",
            params={"before": cursor},
            headers=headers,
        ).status_code == 403
        preference = inbox_path + "/preferences"
        assert client.put(
            base + "/tenants/" + other_tenant + "/inbox/preferences",
            params={"enabled": "false"},
            headers=headers,
        ).status_code == 403
        assert newest["enabled"] is True
        for enabled in (False, False, True):
            changed = client.put(preference, params={"enabled": enabled}, headers=headers)
            assert changed.status_code == 200 and "no-store" in changed.headers["cache-control"]
            assert changed.json() == {"enabled": enabled}
            page = client.get(inbox_path, headers=headers).json()
            assert page == {**newest, "enabled": enabled}
            # Neither a duplicate opt-out nor opting in revives a muted event.
            assert inbox.post(tenant, local, "muted", "Silent", "Local only") is None
        assert inbox.post(tenant, local, "resumed", "Resumed", "Local only")
        licensed = client.get(base + "/tenants/" + tenant + "/license", headers=headers)
        assert licensed.json()["features"] == [product + ".usage"]
        assert (
            client.get(
                base + "/tenants/" + other_tenant + "/license", headers=headers
            ).status_code
            == 403
        )
        account_url = base + "/tenants/" + tenant + "/account"
        current = client.get(account_url, headers=headers)
        assert current.status_code == 200, (product, current.status_code)
        assert current.json() == {
            "version": 1,
            "product": product,
            "tenant": tenant,
            "subject": local,
            "method": "sso",
            "password_enabled": True,
            "sso_enabled": True,
            "mfa_enrolled": False,
            "organisation_enabled": True,
            "recovery_enabled": True,
        }
        assert "no-store" in current.headers["cache-control"]
        assert (
            client.get(
                base + "/tenants/" + other_tenant + "/account", headers=headers
            ).status_code
            == 403
        )
        profile = base + "/tenants/" + tenant + "/organisation"
        result = client.get(profile, headers=headers)
        assert result.status_code == 200, (product, result.status_code)
        assert result.json()["name"] == "First fixture"
        denied = client.get(
            base + "/tenants/" + other_tenant + "/organisation", headers=headers
        )
        assert denied.status_code == 403 and "Second fixture" not in denied.text
        if product == "accounting":
            for token in (sso, "x" * 40):
                assert (
                    client.get(
                        base + "/companies",
                        headers={"Authorization": "Bearer " + token},
                    ).json()[0]["id"]
                    == tenant
                )
        if product == "office":
            assert (
                client.get(base + "/documents/owner", headers=headers).json() == local
            )
        if product == "imail":
            assert (
                client.post(
                    "/api/v1/webmail/product-session", headers=headers
                ).status_code
                == 200
            )
            assert app.state.sessions.credentials("cookie")[0] == "test@example.org"
        assert client.post(base + "/auth/logout", headers=headers).status_code == 200
        assert client.get(base + "/session", headers=headers).status_code == 401
        if product == "imail":
            from ithute_imail.errors import WebmailError

            try:
                app.state.sessions.credentials("cookie")
            except WebmailError:
                pass
            else:
                raise AssertionError("Delegated mailbox session survived logout")
    for name, client in clients.items():
        for source, token in tokens.items():
            status = client.get(
                "/api/v1/" + name + "/session",
                headers={"Authorization": "Bearer " + token},
            ).status_code
            assert status == (200 if name == source else 401), (name, source, status)
        if secured:
            policy, seed = controls[name]
            url = "/api/v1/" + name + "/tenants/" + tenant + "/security/sessions"
            headers = {"Authorization": "Bearer " + tokens[name]}
            assert client.get(url, headers=headers).json()[0]["method"] == "password"
            policy.enroll(tenant, local, "fixture")
            assert client.get(url, headers=headers).status_code == 401
            verified = authenticate(client, name, factor=seed)
            (entry,) = client.get(
                url, headers={"Authorization": "Bearer " + verified}
            ).json()
            assert entry["mfa"] and entry["method"] == "sso"
        active_token = verified if secured else tokens[name]
        headers = {"Authorization": "Bearer " + active_token}
        url = "/api/v1/" + name + "/session"
        assert client.get(url, headers=headers).status_code == 200
        account_url = "/api/v1/" + name + "/tenants/" + tenant + "/account"
        profile = client.get(account_url, headers=headers).json()
        assert profile["mfa_enrolled"] is secured
        assert profile["method"] == ("sso" if secured else "password")
        registries[name].set_active(tenant, False)
        assert client.get(account_url, headers=headers).status_code == 401
        assert client.get(url, headers=headers).status_code == 401
        registries[name].set_active(tenant, True)
        assert client.get(url, headers=headers).status_code == 401
        login = logins[name]
        assert not login.unlink_identity(tenant, "unrelated", issuer, user)
        assert login.federated(tenant, issuer, user, int(time()) + 300)
        assert login.unlink_identity(tenant, local, issuer, user)
        assert not login.unlink_identity(tenant, local, issuer, user)
        assert login.federated(tenant, issuer, user, int(time()) + 300) is None
        if not secured:
            independent = login.local(tenant, "person@example.org", "test password only")
            assert login.resolve(independent["token"]).subject == local
            login.logout(independent["token"])
        login.provision(other_tenant, local, "sso@example.org", [], external_id=user)
        try:
            login.unlink_identity(other_tenant, local, issuer, user)
        except ValueError:
            pass
        else:
            raise AssertionError("Identity-only account lost its only credential")
        assert login.federated(other_tenant, issuer, user, int(time()) + 300)
        client.close()
    try:
        initialize(engine, PRODUCTS[0])
    except ProgrammingError as exc:
        assert exc.orig.sqlstate == "42P06"
    else:
        raise AssertionError("Existing login schema overwritten")
    engine.dispose()
    if secured:
        print("14 independent security, revocation and SSO MFA flows passed")
    print("14 scoped issuer sign-out and explicit unlink checks passed")
    print("14 provider outage, replay and local session survival checks passed")
    print("14 login schema rollback and retry checks passed")
    print("14 integration and concurrent worker recovery checks passed")
    print("14 private file and reporting checks passed")
    print("14 private notification checks passed")
    print("14 license, bundle and tenant entitlement checks passed")
    print("14 product configuration isolation checks passed")
    print("14 organisation isolation and suspension checks passed")
    print("14 registration, recovery, replay and session revocation checks passed")
    print("14 local and federated product flows and 196 audience checks passed")


if __name__ == "__main__":
    run()
    if "--security" in sys.argv:
        run(secured=True)
