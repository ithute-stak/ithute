"""Disposable Domains renewal-review receipt, no TLS/DNS/provider actions after initial synthetic claim."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from secrets import token_hex, token_urlsafe
from threading import Barrier
from time import time
from uuid import UUID, uuid4

from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from httpx import Client
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from ithute_domains import create_app, storage as m
from ithute_domains.service import Domains, Package
from ithute_shared.licensing import ProductLicenses, Subscription
from .fixture_login import configured_fixture_login
from ithute_shared.login import ProductLogin, initialize as initialize_login
from .browser_controls import (
    enter_field, reply, require_visible_review, run_local, sign_in, sign_out,
    track_compiled_fonts, verify_compiled_fonts,
)
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .domain_certificate_delta import delta

ROOT = "/api/v1/domains"
BUILD = Path(__file__).resolve().parents[2] / "products/domains/frontend/build/web"


@contextmanager
def restricted(restored):
    role, password = "certificate_fixture_operator", token_hex(32)
    with restored.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{password}'")
        db.exec_driver_sql("REVOKE CONNECT ON DATABASE cert_source, cert_auth, cert_cross_auth FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE cert_restore TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA domains TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA domains TO {role}")
        db.exec_driver_sql(f"GRANT INSERT ON domains.renewal_reviews, domains.audit TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (tenant_id) ON domains.accounts TO {role}")
    runtime = create_engine(restored.url.set(username=role, password=password), hide_parameters=True)
    try:
        with runtime.connect() as db:
            assert db.scalar(text("SELECT current_user")) == role
            assert db.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user")) is False
            for table in ("renewal_reviews", "audit", "domains", "draft_records", "orders"):
                for privilege in ("UPDATE", "DELETE", "TRUNCATE"):
                    assert db.scalar(text("SELECT has_table_privilege(current_user, :table, :privilege)"),
                        dict(table="domains."+table, privilege=privilege)) is False
            for name in ("cert_source", "cert_auth", "cert_cross_auth"):
                assert db.scalar(text("SELECT has_database_privilege(current_user, :name, 'CONNECT')"), {"name": name}) is False
        yield runtime
    finally:
        runtime.dispose()


def exercise(source, restored, auth, cross_auth, pg, *, browser, secured):
    tenant, other = uuid4(), uuid4()
    m.initialize(source)
    initialize_login(auth, "domains")
    security = None
    if secured:
        from ithute_shared.security import ProductSecurity, initialize as controls
        controls(auth, "domains")
        security = ProductSecurity("domains", auth)
    login = configured_fixture_login("domains", auth, security=security)
    initialize_login(cross_auth, "hardware")
    cross_login = ProductLogin("hardware", cross_auth)
    identities = {
        "operator": (tenant, uuid4(), ["dns.read", "dns.manage"]),
        "peer": (tenant, uuid4(), ["dns.read", "dns.manage"]),
        "foreign": (other, uuid4(), ["dns.read", "dns.manage"]),
        "reader": (tenant, uuid4(), ["dns.read"]),
        "manager": (tenant, uuid4(), ["dns.manage"]),
    }
    passwords = {label: token_urlsafe(24) for label in identities}
    for label, (org, actor, rights) in identities.items():
        login.provision(str(org), str(actor), label, rights, password=passwords[label])
    cross_secret = token_urlsafe(24)
    cross_login.provision(str(tenant), str(identities["operator"][1]), "operator",
                          ["dns.read", "dns.manage"], password=cross_secret)
    cross_token = cross_login.local(str(tenant), "operator", cross_secret)["token"]
    with source.begin() as db:
        db.execute(m.Account.__table__.insert(), [{"tenant_id": org} for org in (tenant, other)])
    dns, dns_calls, plans, committed = {}, [], [], []
    outage = False

    def plan(org):
        plans.append(org)
        if outage:
            raise OSError("Synthetic package outage")
        return Package(org, True, 4, 8)

    def txt(name):
        dns_calls.append(name)
        return dns[name]

    def no_certificate(*args):
        raise AssertionError("Local review must not probe TLS or issue a certificate")

    path = f"{ROOT}/tenants/{tenant}/certificate-review"
    foreign_path = f"{ROOT}/tenants/{other}/certificate-review"

    def app(engine, *, lose=False, expired=False):
        instance = create_app(verify=login, service=Domains(sessionmaker(engine), plan, txt,
            "mail.example.invalid", certificate=no_certificate))
        ProductLicenses("domains", {"fixture": {"domains": ["orders"]}},
            [Subscription(str(org), "fixture", "active", 0, 1 if expired else int(time())+1800)
             for org in (tenant, other)],
            required={"dns.read": "orders", "dns.manage": "orders"}).install(instance)
        if lose:
            @instance.middleware("http")
            async def lose_reply(request, call_next):
                nonlocal outage
                result = await call_next(request)
                if request.method == "POST" and request.url.path == path and result.status_code == 200:
                    committed.append(200)
                    outage = True
                    return JSONResponse({"detail": "Synthetic committed reply unavailable"}, 503)
                return result
        return instance

    @contextmanager
    def acting(origin, label):
        org = identities[label][0]
        token = login.local(str(org), label, passwords[label])["token"]
        try:
            with Client(base_url=origin, trust_env=False,
                        headers={"Authorization": "Bearer "+token}) as client:
                yield client
        finally:
            login.logout(token)
            assert login.resolve(token) is None

    with _loopback(app(source)) as origin, acting(origin, "operator") as client:
        scope = f"{ROOT}/tenants/{tenant}"
        for name in ("reviewed.invalid", "race.invalid", "unchanged.invalid"):
            claim = client.post(scope+"/claims", json={"name": name, "dns_mode": "external"})
            assert claim.status_code == 201
            row = claim.json()
            dns[row["verification_record_name"]] = [row["verification_value"]]
            assert client.post(scope+"/claims/"+row["id"]+"/verify").json() == {"verified": True}
    dns.clear()
    dns_before = len(dns_calls)
    original = snapshot(source)
    pg("pg_dump", "-Fc", "--schema=domains", "-f", "cert.dump", "cert_source")
    pg("pg_restore", "-e", "-1", "-d", "cert_restore", "cert.dump")
    assert snapshot(restored) == original

    def prepare(client, name, target=path):
        result = client.get(target, params={"name": name})
        assert result.status_code == 200, result.status_code
        return result.json()

    def read(client, review, target=path):
        return client.get(target+"/receipt", params={"request_id": review["request_id"]})

    with restricted(restored) as runtime:
        with _loopback(app(runtime, expired=True)) as origin, acting(origin, "operator") as client:
            assert client.get(path, params={"name": "reviewed.invalid"}).status_code == 403
        with _loopback(app(runtime)) as origin:
            with Client(base_url=origin, trust_env=False) as unsigned:
                assert unsigned.get(path, params={"name": "reviewed.invalid"}).status_code == 401
                assert unsigned.get(path, params={"name": "reviewed.invalid"},
                    headers={"Authorization": "Bearer "+cross_token}).status_code == 401
            with acting(origin, "operator") as client:
                rollback = prepare(client, "reviewed.invalid")
                legit = prepare(client, "race.invalid")
                assert read(client, rollback).status_code == 404
                assert client.post(path, json={**rollback, "zone_revision": 9}).status_code == 409
                with restored.begin() as db:
                    db.exec_driver_sql("ALTER TABLE domains.audit ADD CONSTRAINT cert_reject "
                        f"CHECK (id <> '{rollback['request_id']}') NOT VALID")
                try:
                    assert client.post(path, json=rollback).status_code == 409
                    assert read(client, rollback).status_code == 404
                    assert snapshot(restored) == original
                finally:
                    with restored.begin() as db:
                        db.exec_driver_sql("ALTER TABLE domains.audit DROP CONSTRAINT cert_reject")
                outage = True
                assert client.post(path, json=rollback).status_code == 503
                outage = False
            for label in ("reader", "manager", "foreign"):
                with acting(origin, label) as client:
                    assert client.get(path, params={"name": "reviewed.invalid"}).status_code == 403
                    assert client.post(path, json=rollback).status_code == 403
                    assert read(client, rollback).status_code == 403
            with acting(origin, "peer") as client:
                peer = prepare(client, "race.invalid")
            gate = Barrier(2, timeout=10)
            def attempt(pair):
                label, intent = pair
                with acting(origin, label) as client:
                    gate.wait()
                    reply = client.post(path, json=intent)
                    return reply.status_code, reply.json()
            with ThreadPoolExecutor(max_workers=2) as pool:
                outcomes = list(pool.map(attempt, (("operator", legit), ("peer", peer))))
            assert sorted(code for code, _ in outcomes) == [200, 409]
            winner = next(data for code, data in outcomes if code == 200)
            baseline = snapshot(restored)
            delta(original, baseline, winner)
        instance = app(runtime, lose=True)
        if browser:
            verify_compiled_fonts(BUILD)
            instance.mount("/", StaticFiles(directory=BUILD, html=True))
        with _loopback(instance) as origin:
            saved = None
            if browser:
                def drive(page, origin):
                    nonlocal saved
                    fonts = track_compiled_fonts(page, origin)
                    token = sign_in(page, origin, ROOT, str(tenant), passwords["operator"], login)
                    button = lambda label: page.get_by_role("button", name=label, exact=True)
                    def enter(label, value):
                        field = page.get_by_role("textbox", name=label, exact=False).first
                        field.scroll_into_view_if_needed()
                        enter_field(page, field, value, obscured=False)
                    enter("Certificate domain name", "reviewed.invalid")
                    with reply(page, origin, path+"?name=reviewed.invalid", "GET") as prepared:
                        button("Review verified certificate claim").click()
                    assert prepared.value.status == 200
                    review = prepared.value.json()
                    assert review["name"] == "reviewed.invalid" and review["dns_mode"] == "external"
                    assert review["zone_revision"] == 0 and UUID(review["request_id"]).version == 4
                    labels = ["reviewed.invalid · Certificate renewal review", "DNS mode · external",
                        "Ownership verified · "+review["verified_at"], "Zone revision · 0",
                        "Domain ID · "+review["domain_id"], "Reference · "+review["request_id"],
                        "Pending local review only · No certificate issued"]
                    confirm = button("Confirm pending renewal review")
                    require_visible_review(page, confirm, ["Check certificate renewal details", *labels])
                    with reply(page, origin, path, "POST") as posted:
                        confirm.click()
                    assert posted.value.status == 503 and posted.value.request.post_data_json == review
                    check = button("Check stored renewal receipt")
                    require_visible_review(page, check, ["Reference · "+review["request_id"],
                        "Outcome unconfirmed. Keep the reference and check its stored receipt. Do not repeat the request."])
                    assert not confirm.count()
                    url = path+"/receipt?request_id="+review["request_id"]
                    with reply(page, origin, url, "GET") as recovered:
                        check.click()
                    assert recovered.value.status == 200
                    saved = recovered.value.json()
                    assert saved == dict(review=review, status="pending", issued=False,
                                         requested_at=saved["requested_at"])
                    receipt_labels = ["Stored certificate renewal review", *labels,
                                      "Requested · "+saved["requested_at"]]
                    require_visible_review(page, button("Clear renewal receipt"), receipt_labels)
                    assert not confirm.count()
                    sign_out(page, origin, ROOT, token, login)
                    token = sign_in(page, origin, ROOT, str(tenant), passwords["operator"], login)
                    enter("Renewal review reference", review["request_id"])
                    with reply(page, origin, url, "GET") as fresh:
                        button("Find renewal review receipt").click()
                    assert fresh.value.status == 200 and fresh.value.json() == saved
                    require_visible_review(page, button("Clear renewal receipt"), receipt_labels)
                    assert not confirm.count()
                    sign_out(page, origin, ROOT, token, login)
                    fonts()
                run_local(ROOT, (origin,), drive, [200, 503, 200, 200, 200])
            else:
                with acting(origin, "operator") as client:
                    review = prepare(client, "reviewed.invalid")
                    assert client.post(path, json=review).status_code == 503
                    saved = read(client, review).json()
            assert saved and committed == [200] and outage
            after = snapshot(restored)
            delta(baseline, after, saved)
            count = len(plans)
            with acting(origin, "operator") as client:
                assert read(client, saved["review"]).json() == saved
                assert client.post(path, json=saved["review"]).status_code == 409
            with acting(origin, "peer") as client:
                assert read(client, saved["review"]).status_code == 404
            with acting(origin, "foreign") as client:
                assert read(client, saved["review"], foreign_path).status_code == 404
            assert len(plans) == count and len(dns_calls) == dns_before
            assert snapshot(source) == original and snapshot(restored) == after
    cross_login.logout(cross_token)
    assert cross_login.resolve(cross_token) is None
    print("Domains local pending renewal review: restricted restore, exact receipt, one-winner race, rollback, no provider action",
          "security-enabled" if secured else "local sign-in")


def run(browser=True, secured=False):
    with disposable() as (fresh, pg):
        engines = [fresh("cert_"+name) for name in ("source", "restore", "auth", "cross_auth")]
        try:
            exercise(*engines, pg, browser=browser, secured=secured)
        finally:
            for engine in engines:
                engine.dispose()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--http-only", action="store_true")
    args = parser.parse_args()
    # Security-enabled native HTTP precedes the separately isolated compiled
    # local-login flow. --http-only retains both modes for explicit diagnostics.
    run(browser=False, secured=True)
    run(browser=not args.http_only, secured=False)
