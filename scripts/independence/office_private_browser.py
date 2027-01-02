"""Private Office standalone API and compiled editor on restored synthetic stores."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from pathlib import Path
from secrets import token_hex, token_urlsafe
from threading import Barrier
from time import time
from types import SimpleNamespace
from uuid import uuid4

from cryptography.fernet import Fernet
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, create_engine, text
from sqlalchemy.orm import sessionmaker

from ithute_office import create_app
from ithute_office.cloud import VersionStore, endpoints, register_versions
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize
from ithute_shared.login.storage import accounts
from .browser_controls import (activate, enter_field, replace_focused_field,
    reply, require_visible_review, run_local, track_compiled_fonts, verify_compiled_fonts)
from .measure_tenant_sessions import _loopback
from .office_restore_workload import encrypted_rows
from .rehearse import disposable

ROOT = "/api/v1/office"
BUILD = Path(__file__).resolve().parents[2] / "products/office/frontend/build/web"
KINDS = (("docx", "Word", "Document text", "Exact synthetic word content"),
         ("xlsx", "Excel", "Cell A1", "7281"),
         ("pptx", "PowerPoint", "Slide text", "Exact synthetic slide content"))


@contextmanager
def restricted(restored):
    role, password = "office_private_runtime", token_hex(32)
    with restored.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{password}'")
        db.exec_driver_sql("REVOKE CONNECT ON DATABASE office_private_source, office_private_auth FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE office_private_restore TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {role}")
        db.exec_driver_sql(f"GRANT SELECT, INSERT, DELETE ON public.imail_office_versions TO {role}")
        # Existing optimistic version writes acquire a row lock but never
        # update existing ciphertext. PostgreSQL needs one UPDATE privilege
        # for SELECT FOR UPDATE. Restrict it to the non-content timestamp column.
        db.exec_driver_sql(f"GRANT UPDATE (created) ON public.imail_office_versions TO {role}")
    runtime = create_engine(restored.url.set(username=role, password=password), hide_parameters=True)
    try:
        with runtime.connect() as db:
            assert db.scalar(text("SELECT current_user")) == role
            assert not db.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user"))
            assert not db.scalar(text("SELECT has_schema_privilege(current_user,'public','CREATE')"))
            for database in ("office_private_source", "office_private_auth"):
                assert not db.scalar(text("SELECT has_database_privilege(current_user,:db,'CONNECT')"), {"db": database})
            for column in ("owner", "document", "revision", "kind", "title", "payload"):
                assert not db.scalar(text("SELECT has_column_privilege(current_user,'public.imail_office_versions',:col,'UPDATE')"), {"col": column})
            assert not db.scalar(text("SELECT has_table_privilege(current_user,'public.imail_office_versions','TRUNCATE')"))
        yield runtime
    finally:
        runtime.dispose()


def exercise(*, secured=False, browser=False):
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored, auth = [fresh("office_private_" + suffix) for suffix in ("source", "restore", "auth")]
        for engine in (source, restored, auth):
            stack.callback(engine.dispose)
        table = register_versions(MetaData())
        table.create(source)
        cipher = Fernet(Fernet.generate_key())
        store = VersionStore(table, lambda v: cipher.encrypt(v.encode()).decode(),
                             lambda v: cipher.decrypt(v.encode()).decode())
        tenant, other = str(uuid4()), str(uuid4())
        tenants = {"operator": tenant, "peer": tenant, "member": tenant, "foreign": other}
        subjects = {actor: str(uuid4()) for actor in tenants}
        owners = {actor: token_hex(32) for actor in tenants}
        passwords = {actor: token_urlsafe(24) for actor in tenants}
        binding = {(tenants[actor], subjects[actor]): ("fixture@example.invalid", owners[actor]) for actor in tenants}
        initialize(auth, "office")
        policy = None
        if secured:
            from ithute_shared.security import ProductSecurity, initialize as controls
            controls(auth, "office")
            policy = ProductSecurity("office", auth)
        login = ProductLogin("office", auth, security=policy)
        for actor in tenants:
            login.provision(tenants[actor], subjects[actor], actor,
                [] if actor == "member" else ["office.documents"], password=passwords[actor])
        headers = {actor: {"Authorization": "Bearer " + login.local(
            tenants[actor], actor, passwords[actor])["token"]} for actor in tenants}
        path = lambda actor: f"{ROOT}/tenants/{tenants[actor]}/documents"
        committed = []
        def application(engine, *, licensed=True, lose=False):
            def session():
                with sessionmaker(engine)() as db:
                    yield db
            cloud = SimpleNamespace(get_db=session, store=store,
                routes=lambda prefix, resolve: endpoints(prefix, resolve, get_db=session, store=store))
            app = create_app(login=login, cloud=cloud, owner=lambda t, s: binding.get((t, s)),
                             standalone_documents=True)
            ProductLicenses("office", {"local": {"office": ["documents"]}}, [
                Subscription(org, "local", "active", 0, int(time()) + 1800 if licensed else 1)
                for org in (tenant, other)], required={"office.documents": "documents"}).install(app)
            if lose:
                @app.middleware("http")
                async def unavailable(request, call_next):
                    response = await call_next(request)
                    if (request.method == "POST" and request.url.path == path("operator")
                            and response.status_code == 200):
                        committed.append(response.status_code)
                        return JSONResponse({"detail": "Synthetic stored reply unavailable"}, status_code=503)
                    return response
            return app

        documents = {kind: uuid4().hex for kind, *_ in KINDS}
        def entry(actor, kind, *, revision=1, document=None, marker=None):
            marker = marker or f"Historical synthetic {actor} {kind}"
            return dict(scope=owners[actor], document=document or documents[kind], kind=kind,
                previous=revision-1, title=marker, pages=[dict(title="Sheet1" if kind == "xlsx" else "",
                    text="" if kind == "xlsx" else marker, cells={"A1": "618"} if kind == "xlsx" else {})])
        def save(client, actor, body):
            return client.post(path(actor), json=body, headers=headers[actor])
        def read(client, actor, body, *, url=None):
            query = {key: body[key] for key in ("scope", "document", "kind")}
            return client.get(url or path(actor), params={"action": "open", **query, "revision": body["previous"]+1},
                              headers=headers[actor])
        with TestClient(application(source)) as client:
            for actor in ("operator", "peer", "foreign"):
                for kind, *_ in KINDS:
                    body = entry(actor, kind)
                    assert save(client, actor, body).status_code == 200
                    assert read(client, actor, body).json()["pages"] == body["pages"]
        original = encrypted_rows(table, source)
        assert len(original) == 9
        assert all(row[-2].startswith("gAAAA") and row[-1].startswith("gAAAA") for row in original)
        pg("pg_dump", "-Fc", "--table=public.imail_office_versions", "-f", "office.dump", "office_private_source")
        pg("pg_restore", "-e", "-1", "-d", "office_private_restore", "office.dump")
        assert encrypted_rows(table, restored) == original
        with restricted(restored) as runtime:
            app = application(runtime)
            with TestClient(app, raise_server_exceptions=False) as client:
                for actor in ("operator", "peer", "foreign"):
                    for kind, *_ in KINDS:
                        body = entry(actor, kind)
                        result = read(client, actor, body)
                        assert result.status_code == 200 and result.headers["cache-control"] == "private, no-store"
                        assert result.json()["pages"] == body["pages"] and result.json()["title"] == body["title"]
                        assert result.json()["scope"] == owners[actor]
                        assert result.json()["tenant"] == tenants[actor] and result.json()["product"] == "office"
                body = entry("operator", "docx")
                assert read(client, "peer", body).status_code == 403
                assert read(client, "foreign", body, url=path("operator")).status_code == 403
                assert read(client, "member", body).status_code == 403
                assert client.get(path("operator"), params={"action":"list", "kind":"docx"}).status_code == 401
                with TestClient(application(runtime, licensed=False)) as denied:
                    assert read(denied, "operator", body).status_code == 403
                assert encrypted_rows(table, restored) == original
                race = [entry("operator", "docx", revision=2, marker=f"Independent synthetic edit {i}") for i in range(2)]
                ready = Barrier(2)
                def contender(body):
                    with TestClient(app) as competing:
                        ready.wait(timeout=10)
                        return save(competing, "operator", body).status_code
                with ThreadPoolExecutor(max_workers=2) as pool:
                    outcomes = list(pool.map(contender, race))
                assert sorted(outcomes) == [200, 409]
                winner = race[outcomes.index(200)]
                after_race = encrypted_rows(table, restored)
                assert len(after_race) == 10 and set(original) <= set(after_race)
                assert read(client, "operator", winner).json()["pages"] == winner["pages"]
                assert save(client, "operator", winner).status_code == 200
                assert encrypted_rows(table, restored) == after_race
                # A disposable database constraint forces a late write failure.
                with restored.begin() as db:
                    db.exec_driver_sql("ALTER TABLE public.imail_office_versions ADD CONSTRAINT fixture_reject_revision CHECK (revision < 3)")
                failed = entry("operator", "docx", revision=3, marker="Synthetic rollback")
                assert save(client, "operator", failed).status_code == 409
                assert encrypted_rows(table, restored) == after_race
                with restored.begin() as db:
                    db.exec_driver_sql("ALTER TABLE public.imail_office_versions DROP CONSTRAINT fixture_reject_revision")
                # Withdraw a local peer independently of other tenant actors.
                with auth.begin() as db:
                    db.execute(accounts.update().where(accounts.c.subject == subjects["peer"]).values(active=False))
                status = read(client, "peer", entry("peer", "docx")).status_code
                assert status in (401, 403)
                assert read(client, "operator", winner).status_code == 200
                assert encrypted_rows(table, restored) == after_race
            if browser:
                verify_compiled_fonts(BUILD)
                lost = application(runtime, lose=True)
                lost.mount("/", StaticFiles(directory=BUILD, html=True), name="compiled-office")
                with _loopback(lost) as origin:
                    run_local(ROOT, (origin, tenant, other, passwords, login, owners),
                              browser_workflow, [200, 503, 503, 503, 200, 200, 200, 200, 200])
                assert committed == [200, 200, 200]
                after = encrypted_rows(table, restored)
                assert len(after) == len(after_race) + 3 and set(after_race) <= set(after)
                with TestClient(application(runtime)) as client:
                    additions = set(after) - set(after_race)
                    by_kind = {row[3]: row for row in additions}
                    assert set(by_kind) == {row[0] for row in KINDS}
                    for kind, _, _, content in KINDS:
                        row = by_kind[kind]
                        result = read(client, "operator", dict(kind=kind, scope=owners["operator"],
                            document=row[1], previous=0)).json()
                        assert row[0] == owners["operator"] and row[2] == 1
                        assert result["title"] == f"Synthetic new {kind}"
                        assert (result["pages"][0]["cells"]["A1"] if kind == "xlsx"
                                else result["pages"][0]["text"]) == content
                    assert encrypted_rows(table, restored) == after
            assert encrypted_rows(table, source) == original
    print("Private Office restored encryption, exact no-write receipts, owner isolation, race and rollback:",
          "security enabled" if secured else "local login", "compiled browser" if browser else "native HTTP", flush=True)


def browser_workflow(page, origin, tenant, other, passwords, login, owners):
    def sign_in(org, actor, *, navigate=True):
        if navigate:
            page.goto(origin)
            activate(page, "Sign in to private Office").click()
        activate(page, "Sign in to this product").click()
        fields = page.locator("flt-semantics input, flt-semantics textarea")
        for i, value in enumerate((org, actor, passwords[actor])):
            enter_field(page, fields.nth(i), value, obscured=i == 2)
        with reply(page, origin, ROOT + "/session", "GET") as verified:
            with reply(page, origin, ROOT + "/auth/login", "POST") as signin:
                activate(page, "Sign in").click()
        assert signin.value.status == 200 and verified.value.json()["tenant"] == org
        return signin.value.json()["token"]

    def sign_out(token):
        activate(page, "Sign out").click()
        with reply(page, origin, ROOT + "/auth/logout", "POST") as logout:
            activate(page, "Confirm sign out").click()
        assert logout.value.status == 200 and login.resolve(token) is None
        activate(page, "Sign in to this product").wait_for()

    def field(label):
        return page.get_by_role("textbox", name=label, exact=False).first

    def back():
        activate(page, "Back").click()

    def saved_field(label, expected):
        field(label).click()
        page.wait_for_function("""value => {
          let e = document.activeElement;
          while (e?.shadowRoot?.activeElement) e = e.shadowRoot.activeElement;
          return (e instanceof HTMLInputElement || e instanceof HTMLTextAreaElement)
            && e.value === value;
        }""", arg=expected)
        page.keyboard.press("Tab")

    check_fonts = track_compiled_fonts(page, origin)
    token = sign_in(tenant, "operator")
    endpoint = f"{ROOT}/tenants/{tenant}/documents"
    for kind, label, content_field, value in KINDS:
        activate(page, f"New {label}").click()
        field("File name").click()
        replace_focused_field(page, "Untitled", f"Synthetic new {kind}")
        enter_field(page, field(content_field), value, obscured=False)
        page.keyboard.press("Tab")
        with reply(page, origin, endpoint, "POST") as saved:
            activate(page, "Save to cloud").click()
        assert saved.value.status == 503
        sent = saved.value.request.post_data_json
        assert sent["scope"] == owners["operator"] and sent["kind"] == kind
        assert sent["previous"] == 0 and sent["title"] == f"Synthetic new {kind}"
        assert (sent["pages"][0]["cells"]["A1"] if kind == "xlsx" else sent["pages"][0]["text"]) == value
        check = activate(page, "Check stored version")
        require_visible_review(page, check, ["Cloud save unconfirmed. Check the stored version before saving again."])
        with page.expect_response(lambda r: r.url.startswith(origin + endpoint + "?")
                and r.request.method == "GET") as reopened:
            check.click()
        assert reopened.value.status == 200
        exact = reopened.value.json()
        assert exact["pages"] == sent["pages"] and exact["title"] == sent["title"]
        assert exact["document"] == sent["document"] and exact["revision"] == 1 and exact["scope"] == sent["scope"]
        assert exact["tenant"] == tenant and exact["product"] == "office"
        activate(page, "Autosaved · v1").wait_for()
        back()
        activate(page, f"New {label}").wait_for()
    sign_out(token)
    # New authenticated workspace: verify the stored contents in actual editor
    # controls for each format, then prove a different owner cannot see them.
    token = sign_in(tenant, "operator", navigate=False)
    for kind, label, content_field, value in KINDS:
        activate(page, f"{label} cloud files").click()
        title = f"Synthetic new {kind}"
        entry = activate(page, "Open " + title)
        entry.click()
        saved_field("File name", title)
        saved_field(content_field, value)
        back()
        back()
    sign_out(token)
    token = sign_in(other, "foreign", navigate=False)
    for kind, label, _, _ in KINDS:
        activate(page, f"{label} cloud files").click()
        activate(page, f"Open Historical synthetic foreign {kind}").wait_for()
        assert page.get_by_role("button", name=f"Open Synthetic new {kind}", exact=True).count() == 0
        back()
    sign_out(token)
    check_fonts()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--http-only", action="store_true")
    args = parser.parse_args()
    exercise(secured=True)
    exercise(browser=not args.http_only)
