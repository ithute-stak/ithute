"""Reviewed local project state, atomic audit, and compiled restore receipt.

All databases/accounts/placement decisions are disposable synthetic fixtures.
No provider, workload, deployment, DNS or external network is contacted.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack
from dataclasses import replace
from pathlib import Path
from secrets import token_hex, token_urlsafe
from threading import Barrier, Event
from time import time
from uuid import UUID, uuid4

from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from ithute_hosting import create_app
from ithute_hosting.service import Hosting, Package, Placement, VerifiedDomain
from ithute_hosting.storage import Account, Audit, HostingProject, initialize
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize as initialize_login
from ithute_shared.security import ProductSecurity, initialize as security_controls
from .browser_controls import (activate, enter_field, reply, require_visible_review,
                               run_local, sign_in, sign_out, track_compiled_fonts,
                               verify_compiled_fonts)
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .hosting_project_status_delta import exact_delta

PRODUCT = "hosting"
ROOT = "/api/v1/hosting"
BUILD = Path(__file__).resolve().parents[2] / "products/hosting/frontend/build/web"


@contextmanager
def restricted(restored):
    role, password = "project_status_fixture", token_hex(32)
    with restored.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{password}'")
        db.exec_driver_sql("REVOKE CONNECT ON DATABASE project_status_source, project_status_auth, project_status_cross FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE project_status_restore TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA hosting TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA hosting TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (tenant_id) ON hosting.hosting_accounts TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (status, updated_at) ON hosting.hosting_projects TO {role}")
        db.exec_driver_sql(f"GRANT INSERT ON hosting.hosting_audit TO {role}")
    runtime = create_engine(restored.url.set(username=role, password=password), hide_parameters=True)
    try:
        with runtime.connect() as db:
            assert db.scalar(text("SELECT current_user")) == role
            assert not db.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user"))
            assert not db.scalar(text("SELECT has_schema_privilege(current_user,'hosting','CREATE')"))
            for name in ("project_status_source", "project_status_auth", "project_status_cross"):
                assert not db.scalar(text("SELECT has_database_privilege(current_user,:name,'CONNECT')"), {"name": name})
            for table in ("hosting_projects", "hosting_databases", "hosting_audit", "hosting_sources"):
                for privilege in ("DELETE", "TRUNCATE"):
                    assert not db.scalar(text("SELECT has_table_privilege(current_user,:t,:p)"),
                                         {"t": "hosting." + table, "p": privilege})
            for column in ("status", "updated_at", "node_id", "tenant_id", "storage_mb"):
                permitted = db.scalar(text("SELECT has_column_privilege(current_user,'hosting.hosting_projects',:c,'UPDATE')"),
                                      {"c": column})
                assert permitted == (column in {"status", "updated_at"})
            assert not db.scalar(text("SELECT has_table_privilege(current_user,'hosting.hosting_databases','INSERT')"))
        yield runtime
    finally:
        runtime.dispose()


def exercise(*, secured, browser, client_factory=TestClient):
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored, auth, cross = [fresh("project_status_" + n) for n in ("source", "restore", "auth", "cross")]
        for engine in (source, restored, auth, cross):
            stack.callback(engine.dispose)
        initialize(source)
        initialize_login(auth, PRODUCT)
        initialize_login(cross, "domains")
        security = None
        if secured:
            security_controls(auth, PRODUCT)
            security = ProductSecurity(PRODUCT, auth)
        login = ProductLogin(PRODUCT, auth, security=security)
        tenant, foreign, node, foreign_node, domain = (uuid4() for _ in range(5))
        subjects = {n: uuid4() for n in ("operator", "peer", "reader", "foreign")}
        passwords = {n: token_urlsafe(24) for n in subjects}
        tenants = {n: foreign if n == "foreign" else tenant for n in subjects}
        for n in subjects:
            rights = ["hosting.read"] if n == "reader" else ["hosting.read", "hosting.manage"]
            login.provision(str(tenants[n]), str(subjects[n]), n, rights, password=passwords[n])
        tokens = {n: login.local(str(tenants[n]), n, passwords[n])["token"] for n in subjects}
        headers = {n: {"Authorization": "Bearer " + token} for n, token in tokens.items()}
        cross_login = ProductLogin("domains", cross)
        secret = token_urlsafe(24)
        cross_login.provision(str(tenant), str(subjects["operator"]), "operator",
                              ["hosting.read", "hosting.manage"], password=secret)
        other_token = cross_login.local(str(tenant), "operator", secret)["token"]
        with source.begin() as db:
            db.execute(Account.__table__.insert(), [{"tenant_id": org} for org in (tenant, foreign)])
        plans = {org: Package(org, uuid4(), "local", "Local", True, 1024, 1000, 512,
                              3, 4096, 1, 1024, 1024) for org in (tenant, foreign)}
        zone = VerifiedDomain(tenant, domain, "fixture.invalid", True)
        unavailable, lose = Event(), Event()
        provider_calls, committed = [], []

        def package(org):
            provider_calls.append(("billing", org))
            if unavailable.is_set():
                raise OSError("Synthetic billing outage")
            return plans[org]

        def resolve(org, key):
            provider_calls.append(("domain", org))
            if unavailable.is_set():
                raise OSError("Synthetic domain outage")
            return zone if org == tenant and key == domain else None

        def place(**kw):
            org = kw["tenant_id"]
            provider_calls.append(("synthetic-placement", org))
            return Placement(org, node if org == tenant else foreign_node, "local", 1)

        def prohibited(*args, **kwargs):
            raise AssertionError("External placement or secret action prohibited")

        base = f"{ROOT}/tenants/{tenant}"
        foreign_base = f"{ROOT}/tenants/{foreign}"
        change_path = base + "/projects/status-change"
        review_path = base + "/projects/status-review"
        receipt_path = base + "/projects/status-receipt"

        def app_for(engine, *, initial=False, licensed=True, browser_app=False):
            app = create_app(verify=login, service=Hosting(
                sessionmaker(engine), package, resolve, place if initial else prohibited, prohibited))
            ProductLicenses(PRODUCT, {"local": {PRODUCT: ["manage"]}}, [
                Subscription(str(org), "local", "active", 0, int(time()) + 1200 if licensed else 1)
                for org in (tenant, foreign)], required={
                    "hosting.read": "manage", "hosting.manage": "manage",
                }).install(app)
            if browser_app:
                @app.middleware("http")
                async def lose_reply(request, call_next):
                    response = await call_next(request)
                    if request.method == "POST" and request.url.path == change_path:
                        committed.append(response.status_code)
                        if response.status_code == 200 and lose.is_set():
                            return JSONResponse({"detail": "Synthetic reply unavailable"}, status_code=503)
                    return response
                app.mount("/", StaticFiles(directory=BUILD, html=True))
            return app

        def create(client, orgpath, name, who, domain_link=False):
            body = dict(name=name, runtime="static", storage_mb=512, memory_mb=256,
                        cpu_millicores=300, pid_limit=64, accept_hosting_rules=True)
            if domain_link:
                body.update(domain_id=str(domain), hostname="project.fixture.invalid")
            response = client.post(orgpath + "/projects", json=body, headers=headers[who])
            assert response.status_code == 201, response.status_code
            return response.json()["id"]

        with client_factory(app_for(source, initial=True)) as client:
            main_id = create(client, base, "Fixture project", "operator", True)
            race_id = create(client, base, "Race project", "operator")
            foreign_id = create(client, foreign_base, "Foreign project", "foreign")
        pg("pg_dump", "-Fc", "--schema=hosting", "-f", "project-status.dump", "project_status_source")
        pg("pg_restore", "-e", "-1", "-d", "project_status_restore", "project-status.dump")
        original = snapshot(source)
        assert snapshot(restored) == original
        provider_calls.clear()

        def prepare(client, key, target, actor="operator"):
            return client.get(review_path, params={"project_id": key, "target_status": target}, headers=headers[actor])

        def submit(client, body, actor="operator"):
            return client.post(change_path, json=body, headers=headers[actor])

        def lookup(client, body, actor="operator"):
            return client.get(receipt_path, params={"request_id": body["request_id"]}, headers=headers[actor])

        with restricted(restored) as runtime:
            app = app_for(runtime)
            with client_factory(app) as client, client_factory(app_for(runtime, licensed=False)) as unlicensed:
                assert prepare(client, main_id, "suspended", "reader").status_code == 403
                assert prepare(client, foreign_id, "suspended").status_code == 404
                assert prepare(unlicensed, main_id, "suspended").status_code == 403
                assert client.get(review_path, params={"project_id": main_id, "target_status": "suspended"},
                                  headers={"Authorization": "Bearer " + other_token}).status_code == 401
                unavailable.set()
                before = prepare(client, main_id, "suspended").json()
                assert not provider_calls
                assert submit(client, dict(before, storage_mb=513)).status_code == 409
                assert submit(client, before, "peer").status_code == 403
                assert lookup(client, before).status_code == 404
                with restored.begin() as db:
                    req = UUID(before["request_id"])
                    db.exec_driver_sql(f"ALTER TABLE hosting.hosting_audit ADD CONSTRAINT fixture_rollback CHECK (id <> '{req}') NOT VALID")
                assert submit(client, before).status_code == 409
                assert lookup(client, before).status_code == 404
                assert snapshot(restored) == original
                with restored.begin() as db:
                    db.exec_driver_sql("ALTER TABLE hosting.hosting_audit DROP CONSTRAINT fixture_rollback")
                contenders = [prepare(client, race_id, "suspended", n).json() for n in ("operator", "peer")]
                barrier = Barrier(2)
                def compete(index):
                    with client_factory(app) as contender:
                        barrier.wait(timeout=10)
                        return submit(contender, contenders[index], ("operator", "peer")[index])
                with ThreadPoolExecutor(max_workers=2) as pool:
                    outcomes = list(pool.map(compete, range(2)))
                assert sorted(r.status_code for r in outcomes) == [200, 409]
                winner = 0 if outcomes[0].status_code == 200 else 1
                actor = ("operator", "peer")[winner]
                saved = outcomes[winner].json()
                after_race = snapshot(restored)
                exact_delta(original, after_race, saved)
                assert lookup(client, contenders[winner], actor).json() == saved
                assert lookup(client, contenders[1-winner], ("operator", "peer")[1-winner]).status_code == 404
                assert submit(client, contenders[winner], actor).status_code == 409
                assert snapshot(restored) == after_race and not provider_calls

                if not browser:
                    result = submit(client, before)
                    assert result.status_code == 200
                    confirmed = result.json()
                    after_suspend = snapshot(restored)
                    exact_delta(after_race, after_suspend, confirmed)
                    assert lookup(client, before).json() == confirmed
                    assert not provider_calls
                    assert prepare(client, main_id, "configured").status_code == 503
                    unavailable.clear()
                    plans[tenant] = replace(plans[tenant], hosting_enabled=False)
                    assert prepare(client, main_id, "configured").status_code == 402
                    plans[tenant] = replace(plans[tenant], hosting_enabled=True)
                    zone = replace(zone, verified=False)
                    assert prepare(client, main_id, "configured").status_code == 409
                    zone = replace(zone, verified=True)
                    resumed = prepare(client, main_id, "configured").json()
                    final = submit(client, resumed)
                    assert final.status_code == 200
                    exact_delta(after_suspend, snapshot(restored), final.json())
                    assert lookup(client, resumed).json() == final.json()
                    assert lookup(client, before).status_code == 409

            if browser:
                lose.set()
                with _loopback(app_for(runtime, browser_app=True)) as origin:
                    def drive(page, local_origin):
                        fonts = track_compiled_fonts(page, local_origin)
                        token = sign_in(page, local_origin, ROOT, str(tenant), passwords["operator"], login)
                        def button(label):
                            return activate(page, label)
                        def edit(label, value):
                            field = page.get_by_role("textbox", name=label, exact=False).first
                            field.scroll_into_view_if_needed()
                            enter_field(page, field, value, obscured=False)
                        def action(target, caption, start_status):
                            edit("Project ID or slug for change", "fixture-project")
                            review_url = review_path + "?project_id=" + main_id + "&target_status=" + target
                            with reply(page, local_origin, review_url, "GET") as reviewed:
                                button(caption).click()
                            assert reviewed.value.status == 200
                            expected = reviewed.value.json()
                            ref = expected["request_id"]
                            assert UUID(ref).version == 4
                            assert expected["project_id"] == main_id and expected["node_id"] == str(node)
                            assert expected["domain_id"] == str(domain)
                            assert expected["status"] == start_status and expected["target_status"] == target
                            confirm = button("Confirm local status change")
                            labels = [
                                f"Fixture project · {start_status} to {target}",
                                "Project · fixture-project · static",
                                f"Project ID · {main_id}", f"Node · {node}",
                                "Hostname · project.fixture.invalid", f"Domain ID · {domain}",
                                "512 MB storage · 256 MB memory", "300 millicores · 64 processes",
                                f"Reviewed update · {expected['updated_at']}",
                                f"Prior audit events · {expected['history_count']}",
                                f"Reference · {ref}",
                                "Local control-plane metadata only. No workload or DNS operation. Quota stays reserved.",
                            ]
                            require_visible_review(page, confirm, ["Review project status change", *labels])
                            pre = snapshot(restored)
                            with reply(page, local_origin, change_path, "POST") as saved:
                                confirm.click()
                            assert saved.value.status == 503 and saved.value.request.post_data_json == expected
                            check = button("Check project status receipt")
                            require_visible_review(page, check, [f"Reference · {ref}",
                                "Status change unconfirmed. Check its receipt before any new request."])
                            with reply(page, local_origin, receipt_path + "?request_id=" + ref, "GET") as got:
                                check.click()
                            assert got.value.status == 200
                            actual = got.value.json()
                            assert actual["review"] == expected and actual["status"] == target
                            require_visible_review(page, button("Clear project status receipt"),
                                ["Confirmed project status", *labels, f"Stored status · {target}",
                                 f"Confirmed update · {actual['updated_at']}"])
                            assert not confirm.count()
                            exact_delta(pre, snapshot(restored), actual)
                            return ref, actual
                        edit("Project name, slug or ID", "fixture-project")
                        with reply(page, local_origin, base + "/projects", "GET") as listing:
                            button("Find local project").click()
                        assert listing.value.status == 200
                        # Check the actual response before attributing a missing
                        # visible label to rendering; no synthetic DOM changes.
                        rows = listing.value.json()["items"]
                        matching = [row for row in rows if row["slug"] == "fixture-project"]
                        assert len(matching) == 1, "Unexpected exact synthetic project slug count"
                        row = matching[0]
                        actual = {key: row[key] for key in
                                  ("id", "name", "slug", "status", "storage_mb", "node_id", "domain_id")}
                        assert actual == {"id": main_id, "name": "Fixture project",
                                          "slug": "fixture-project", "status": "configured",
                                          "storage_mb": 512, "node_id": str(node),
                                          "domain_id": str(domain)}, "Unexpected synthetic listed project metadata"
                        print("Actual exact synthetic local project lookup values verified", flush=True)
                        require_visible_review(page, button("Find local project"),
                            ["Fixture project · configured", f"Project ID · {main_id}",
                             "Slug · fixture-project · 512 MB reserved"])
                        ref, first = action("suspended", "Review suspension", "configured")
                        assert not provider_calls
                        sign_out(page, local_origin, ROOT, token, login)
                        token2 = sign_in(page, local_origin, ROOT, str(tenant), passwords["operator"], login)
                        edit("Status receipt reference", ref)
                        with reply(page, local_origin, receipt_path + "?request_id=" + ref, "GET") as fresh_read:
                            button("Check project status receipt").click()
                        assert fresh_read.value.status == 200 and fresh_read.value.json() == first
                        require_visible_review(page, button("Clear project status receipt"),
                            ["Confirmed project status", "Stored status · suspended", f"Reference · {ref}"])
                        assert not provider_calls
                        button("Clear project status receipt").click()
                        # Fresh login reset the fields; no resubmit of the first change.
                        unavailable.clear()
                        _, final = action("configured", "Review resumption", "suspended")
                        assert final["status"] == "configured"
                        assert provider_calls == [("billing", tenant), ("domain", tenant)] * 2
                        assert committed == [200, 200]
                        sign_out(page, local_origin, ROOT, token2, login)
                        fonts()
                    run_local(ROOT, (origin,), drive, [200, 503, 200, 200, 503, 200])
            final = snapshot(restored)
            assert snapshot(source) == original
            with client_factory(app) as client:
                result = client.get(base + "/usage", headers=headers["operator"])
                assert result.status_code == 200 and result.json()["hosted_projects"] == 2
                assert lookup(client, before, "peer").status_code == 404
            assert snapshot(restored) == final
            with sessionmaker(restored)() as db:
                rows = {str(row.id): row for row in db.scalars(select(HostingProject))}
                assert rows[main_id].status == "configured" and rows[race_id].status == "suspended"
                assert rows[foreign_id].status == "configured" and rows[foreign_id].tenant_id == foreign
                assert len(list(db.scalars(select(Audit)))) == 6
            for token in tokens.values():
                login.logout(token)
                assert login.resolve(token) is None
            cross_login.logout(other_token)
    print("Hosting exact local status, rollback, one-winner race, quota, owner receipt and isolation:",
          "secured compiled Chromium" if browser else "native local authentication", flush=True)


if __name__ == "__main__":
    verify_compiled_fonts(BUILD)
    exercise(secured=False, browser=False)
    exercise(secured=True, browser=True)
