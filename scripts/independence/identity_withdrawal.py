"""Isolated, restricted Identity withdrawal restore and compiled operator flow.

Explicit synthetic fixtures only, no external issuer or communication. Never
accept connection options; credentials and full reconciliations stay in memory.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
import json
from pathlib import Path
from secrets import token_hex, token_urlsafe
from threading import Barrier
from time import time
from unittest.mock import patch

from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import SQLAlchemyError

from ithute_identity import create_app
from ithute_shared import Lifecycle
from ithute_shared.licensing import ProductLicenses
from .fixture_login import configured_fixture_login
from ithute_shared.login import ProductLogin, fingerprint, initialize
from ithute_shared.login.lifecycle import initialize as init_lifecycle
from ithute_shared.login.oidc import Identity
from ithute_shared.login.organisations import Organisations, initialize as init_organisations
from ithute_shared.login.storage import accounts, sessions
from ithute_shared.login.withdrawal_policy import validate_receipt
from ithute_shared.security import ProductSecurity, initialize as init_security

from .browser_controls import (reply, require_visible_review, run_local, sign_in,
                               sign_out, track_compiled_fonts, verify_compiled_fonts)
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot

ROOT = "/api/v1/identity"
TENANT, FOREIGN, SUBJECT = "fixture-one", "fixture-two", "fixture-operator"
MANAGE = ("identity.read", "identity.manage")
PATH = f"{ROOT}/tenants/{TENANT}/withdrawal"
BUILD = Path(__file__).resolve().parents[2] / "products/identity/frontend/build/web"
SCHEMA = "product_login"
RECEIPTS = "identity_withdrawal_receipts_v1"


def auth(token):
    return {"Authorization": "Bearer " + token}


def rows(state, table):
    return [json.loads(row) for row in state[(SCHEMA, table)]]


def by(rows_, key):
    return {r[key]: r for r in rows_}


def reconcile(before, after, removed, receipt, secured):
    """Assert exact row deltas across all restored tables, including immutable history."""
    assert before.keys() == after.keys()
    prior = by(rows(before, "accounts"), "id")
    (account,) = [key for key, row in prior.items()
                  if (row["tenant"], row["subject"]) == (TENANT, SUBJECT)]
    assert prior[account]["issuer"] is not None and prior[account]["external_id"] is not None
    prior[account].update(issuer=None, external_id=None)
    assert prior == by(rows(after, "accounts"), "id")
    remaining = by(rows(before, "sessions"), "fingerprint")
    for key in removed:
        assert remaining.pop(key)["account"] == account
    assert remaining == by(rows(after, "sessions"), "fingerprint")
    assert rows(before, RECEIPTS) == []
    assert rows(after, RECEIPTS) == [dict(account=account, tenant=TENANT, subject=SUBJECT, receipt=receipt)]
    changing = {"accounts", "sessions", RECEIPTS}
    if secured:
        devices = by(rows(before, "security_devices"), "fingerprint")
        for key in removed:
            devices.pop(key, None)  # Pending SSO has not acquired a device.
        assert devices == by(rows(after, "security_devices"), "fingerprint")
        old = by(rows(before, "security_events"), "id")
        now = by(rows(after, "security_events"), "id")
        assert all(now.pop(key) == row for key, row in old.items())
        (event,) = now.values()
        assert (event["tenant"], event["action"], event["target"]) == (TENANT, "identity.unlinked", SUBJECT)
        changing.update(("security_devices", "security_events"))
    for key in before:
        if key not in {(SCHEMA, table) for table in changing}:
            assert before[key] == after[key], key


@contextmanager
def restricted(restored, secured):
    role, password = "withdrawal_runtime", token_hex(32)
    assert restored.url.host == "127.0.0.1" and restored.url.database == "withdrawal_restored"
    denied_databases = ("withdrawal_source", "withdrawal_partial", "withdrawal_other_product")
    with restored.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{password}'")
        for database in (*denied_databases, "withdrawal_restored"):
            db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {database} FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE withdrawal_restored TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA product_login TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA product_login TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (issuer, external_id, failures, retry) ON product_login.accounts TO {role}")
        db.exec_driver_sql(f"GRANT INSERT, DELETE ON product_login.sessions TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (expires) ON product_login.sessions TO {role}")
        # Existing SHARE row-lock convention: no tenant status write privilege.
        db.exec_driver_sql(f"GRANT UPDATE (name) ON product_login.organisations TO {role}")
        db.exec_driver_sql(f"GRANT INSERT ON product_login.{RECEIPTS} TO {role}")
        if secured:
            db.exec_driver_sql(f"GRANT INSERT ON product_login.security_events TO {role}")
            db.exec_driver_sql(f"GRANT USAGE ON SEQUENCE product_login.security_events_id_seq TO {role}")
            db.exec_driver_sql(f"GRANT INSERT, DELETE ON product_login.security_devices TO {role}")
            db.exec_driver_sql(f"GRANT UPDATE (last_step, failures, retry) ON product_login.security_factors TO {role}")
    engine = create_engine(restored.url.set(username=role, password=password), hide_parameters=True)
    try:
        with engine.connect() as db:
            assert db.scalar(text("SELECT current_user")) == role
            assert not db.scalar(text("SELECT rolsuper OR rolcreaterole OR rolcreatedb FROM pg_roles WHERE rolname=current_user"))
            for database in denied_databases:
                assert not db.scalar(text("SELECT has_database_privilege(current_user, :db, 'CONNECT')"), {"db": database})
            assert not db.scalar(text("SELECT has_column_privilege(current_user, 'product_login.organisations', 'active', 'UPDATE')"))
            assert not db.scalar(text("SELECT has_schema_privilege(current_user, 'product_login', 'CREATE')"))
            for col in ("permissions", "tenant", "subject", "active", "username", "salt", "digest"):
                assert not db.scalar(text("SELECT has_column_privilege(current_user, 'product_login.accounts', :column, 'UPDATE')"), {"column": col})
            for privilege in ("UPDATE", "DELETE", "TRUNCATE"):
                assert not db.scalar(text("SELECT has_table_privilege(current_user, :name, :p)"), {"name": f"{SCHEMA}.{RECEIPTS}", "p": privilege})
            for privilege in ("INSERT", "DELETE", "TRUNCATE"):
                assert not db.scalar(text("SELECT has_table_privilege(current_user, 'product_login.accounts', :p)"), {"p": privilege})
        yield engine
    finally:
        engine.dispose()


@contextmanager
def late_failure(restored):
    with restored.begin() as db:
        db.exec_driver_sql("CREATE FUNCTION product_login.fixture_withdrawal_failure() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'synthetic receipt failure'; END $$")
        db.exec_driver_sql(f"CREATE TRIGGER fixture_withdrawal_failure AFTER INSERT ON product_login.{RECEIPTS} FOR EACH STATEMENT EXECUTE FUNCTION product_login.fixture_withdrawal_failure()")
    try:
        yield
    finally:
        with restored.begin() as db:
            db.exec_driver_sql(f"DROP TRIGGER fixture_withdrawal_failure ON product_login.{RECEIPTS}")
            db.exec_driver_sql("DROP FUNCTION product_login.fixture_withdrawal_failure()")


def exercise(secured=False, browser=False, *, client_factory=TestClient):
    assert not (secured and browser)
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored, partial = (fresh("withdrawal_"+name) for name in ("source", "restored", "partial"))
        for engine in (source, restored, partial):
            stack.callback(engine.dispose)
        issuer = Identity("https://issuer.fixture.invalid", "fixture-client",
                          "synthetic-unused-key", "https://identity.fixture.invalid")
        stack.enter_context(patch.object(Identity, "exchange", side_effect=AssertionError("Forbidden issuer request")))
        initialize(source, "identity")
        init_lifecycle(source, "identity")
        init_organisations(source, "identity")
        isolated_other = fresh("withdrawal_other_product")
        stack.callback(isolated_other.dispose)
        initialize(isolated_other, "accounting")
        other_product = ProductLogin("accounting", isolated_other)
        other_password = token_urlsafe(24)
        other_product.provision(TENANT, SUBJECT, "operator", ["accounting.read"], password=other_password)
        wrong_product = other_product.local(TENANT, "operator", other_password)["token"]
        other_baseline = snapshot(isolated_other)
        provider, otp = None, None
        factor_time = 1_800_000_000
        if secured:
            import pyotp
            seed = pyotp.random_base32()
            otp = pyotp.TOTP(seed)
            provider = lambda tenant, subject, ref: seed if (tenant, subject, ref) == (TENANT, SUBJECT, "fixture-factor") else None
            init_security(source, "identity")
        def product(engine):
            return configured_fixture_login("identity", engine, identity=issuer,
                                organisations=Organisations(engine, "identity"),
                                security=ProductSecurity("identity", engine, secret=provider) if secured else None)
        original = product(source)
        for tenant in (TENANT, FOREIGN, "paused-fixture"):
            original.organisations.create(tenant, tenant)
        policy = [(TENANT, SUBJECT), (FOREIGN, SUBJECT), (TENANT, "reader")]
        unconfigured = snapshot(source)
        # Absence of the explicit v1 table must prevent opt-in rather than
        # silently creating a schema or accepting an unreconciled store.
        try:
            Lifecycle(original, reviewed_withdrawals=policy)
        except SQLAlchemyError:
            pass
        else:
            raise AssertionError("Missing withdrawal schema did not fail closed")
        assert snapshot(source) == unconfigured
        with client_factory(create_app(verify=original, lifecycle=Lifecycle(original))) as default:
            assert default.get(PATH).status_code == 404
        Lifecycle.initialize_reviewed_withdrawal(source)
        pw, outside_pw, read_pw, unlisted_pw = (token_urlsafe(24) for _ in range(4))
        original.provision(TENANT, SUBJECT, "operator", MANAGE, password=pw, external_id="fixture-external")
        original.provision(FOREIGN, SUBJECT, "operator", MANAGE, password=outside_pw, external_id="fixture-external")
        original.provision(TENANT, "reader", "reader", ["identity.read"], password=read_pw, external_id="reader-external")
        original.provision(TENANT, "unlisted", "unlisted", MANAGE, password=unlisted_pw, external_id="unlisted-external")
        paused_pw = token_urlsafe(24)
        original.provision("paused-fixture", SUBJECT, "operator", MANAGE, password=paused_pw, external_id="paused-external")
        paused = original.local("paused-fixture", "operator", paused_pw)["token"]
        original.organisations.set_active("paused-fixture", False)
        assert original.resolve(paused) is None
        if secured:
            original.security.enroll(TENANT, SUBJECT, "fixture-factor")
        with patch("ithute_shared.security.time", return_value=factor_time):
            operator = original.local(TENANT, "operator", pw, code=otp.at(factor_time) if secured else None)["token"]
        outsider = original.local(FOREIGN, "operator", outside_pw)["token"]
        reader = original.local(TENANT, "reader", read_pw)["token"]
        unlisted = original.local(TENANT, "unlisted", unlisted_pw)["token"]

        def federation(store, tenant, completed):
            token = store.federated(tenant, issuer.issuer, "fixture-external", int(time()) + 900)["token"]
            if completed:
                # Controlled synthetic post-handoff state, not a live issuer exchange.
                with store.engine.begin() as db:
                    db.execute(sessions.update().where(sessions.c.fingerprint == fingerprint(token)).values(pending_until=None))
                    if secured:
                        row = db.execute(select(accounts).filter_by(tenant=tenant, subject=SUBJECT)).one()
                        store.security.track(db, row, fingerprint(token), "other", "sso", 0)
            return token
        pending, active, foreign_sso = federation(original, TENANT, False), federation(original, TENANT, True), federation(original, FOREIGN, True)
        original_state = snapshot(source)
        pg("pg_dump", "-Fc", "--schema=product_login", "-f", "withdrawal.dump", "withdrawal_source")
        pg("pg_restore", "-e", "-1", "-d", "withdrawal_restored", "withdrawal.dump")
        assert original_state == snapshot(restored)
        pg("pg_dump", "-Fc", "--schema=product_login", "--exclude-table=product_login."+RECEIPTS,
           "-f", "withdrawal-partial.dump", "withdrawal_source")
        pg("pg_restore", "-e", "-1", "-d", "withdrawal_partial", "withdrawal-partial.dump")
        assert (SCHEMA, RECEIPTS) not in snapshot(partial)
        try:
            Lifecycle(product(partial), reviewed_withdrawals=policy)
        except SQLAlchemyError:
            pass
        else:
            raise AssertionError("Incomplete receipt archive was accepted")
        partial_baseline = snapshot(partial)
        with restricted(restored, secured) as runtime:
            login = product(runtime)
            app = create_app(verify=login, lifecycle=Lifecycle(login, reviewed_withdrawals=policy))
            assert login.resolve(active) is not None and login.resolve(pending) is None
            saved = []
            if browser:
                @app.middleware("http")
                async def lose_one_reply(request, call_next):
                    result = await call_next(request)
                    if request.method == "POST" and request.url.path == PATH:
                        saved.append(result.status_code)
                        if result.status_code == 200:
                            return JSONResponse({"detail": "Synthetic committed reply unavailable"}, 503,
                                                headers={"Cache-Control": "no-store"})
                    return result
            with client_factory(app) as client:
                def get(token, path=PATH, **kw):
                    result = client.get(path, headers=auth(token), **kw)
                    assert "no-store" in result.headers.get("cache-control", "")
                    assert token not in result.text and "fixture-external" not in result.text
                    return result
                initial = snapshot(restored)
                assert client.get(PATH).status_code == 401
                assert get(wrong_product).status_code == 401
                assert get(paused, f"{ROOT}/tenants/paused-fixture/withdrawal").status_code == 401
                assert client.post(PATH, headers=auth(wrong_product), json={"review": "0"*64}).status_code == 401
                for token in (outsider, reader, unlisted, active):
                    assert get(token).status_code == 403
                    assert client.post(PATH, headers=auth(token), json={"review": "0"*64}).status_code == 403
                foreign_path = f"{ROOT}/tenants/{FOREIGN}/withdrawal"
                assert get(operator, foreign_path).status_code == 403
                if secured:
                    assert get(outsider, foreign_path).status_code == 403  # Password without enrolled MFA.
                ProductLicenses("identity", {}, [], required={"identity.manage": "withdrawal"}).install(app)
                assert get(operator).status_code == 403
                app.state.access.licenses = None
                assert snapshot(restored) == initial
                review = get(operator, PATH+"/review").json()
                assert set(review) == {"version", "tenant", "subject", "product", "review", "sessions"}
                assert (review["tenant"], review["subject"], review["sessions"]) == (TENANT, SUBJECT, 2)
                assert get(operator, PATH+"/receipt", params={"review_id": review["review"]}).status_code == 404
                assert client.post(PATH, headers=auth(operator), json={"review": review["review"], "subject": "unlisted"}).status_code == 422
                for body in ('{"review":"'+review["review"]+'","review":"'+review["review"]+'"}',
                             '{"review":"'+'a'*257+'"}'):
                    assert client.post(PATH, headers={**auth(operator), "Content-Type": "application/json"},
                                       content=body).status_code == 422
                assert snapshot(restored) == initial
                if not browser:
                    # A new pending SSO handoff invalidates the entire reviewed set.
                    changed = federation(login, TENANT, False)
                    before = snapshot(restored)
                    assert client.post(PATH, headers=auth(operator), json={"review": review["review"]}).status_code == 409
                    assert snapshot(restored) == before
                    checked = get(operator, PATH+"/review").json()
                    assert checked["sessions"] == 3 and checked["review"] != review["review"]
                    payload = {"review": checked["review"]}
                    with late_failure(restored):
                        failure = client.post(PATH, headers=auth(operator), json=payload)
                        assert failure.status_code == 503 and "no-store" in failure.headers.get("cache-control", "")
                        assert operator not in failure.text and snapshot(restored) == before
                    barrier = Barrier(2)
                    def submit(_):
                        with client_factory(app) as contender:
                            barrier.wait(timeout=10)
                            result = contender.post(PATH, headers=auth(operator), json=payload)
                            assert result.status_code == 200 and "no-store" in result.headers.get("cache-control", "")
                            assert operator not in result.text
                            return result.json()
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        first, second = pool.map(submit, range(2))
                    assert first == second and first["sessions"] == 3
                    receipt = validate_receipt(first, TENANT, SUBJECT)
                    committed = snapshot(restored)
                    reconcile(before, committed, {fingerprint(t) for t in (pending, active, changed)}, receipt, secured)
                    assert get(operator, PATH+"/receipt", params={"review_id": checked["review"]}).json() == receipt
                    assert get(operator, PATH+"/receipt", params={"review_id": review["review"]}).status_code == 404
                    assert get(operator, PATH+"/review").status_code == 409
                    assert get(outsider, PATH+"/receipt", params={"review_id": checked["review"]}).status_code == 403
                    assert get(outsider, foreign_path+"/receipt", params={"review_id": checked["review"]}).status_code == (403 if secured else 404)
                    assert client.post(PATH, headers=auth(operator), json=payload).json() == receipt
                    assert snapshot(restored) == committed
                    if secured:
                        with patch("ithute_shared.security.time", return_value=factor_time+30):
                            new = login.local(TENANT, "operator", pw, code=otp.at(factor_time+30))["token"]
                    else:
                        new = login.local(TENANT, "operator", pw)["token"]
                    assert get(new).json()["receipt"] == receipt
                    assert client.post(ROOT+"/auth/logout", headers=auth(new)).status_code == 200
                else:
                    # The middleware observes all preflight POSTs, not just
                    # Chromium's confirmed save. Require the exact denial
                    # history and preserve it in the final count.
                    preflight = (401, 403, 403, 403, 403, 422, 422, 422)
                    assert tuple(saved) == preflight, ("Preflight POST statuses", saved)
                    verify_compiled_fonts(BUILD)
                    app.mount("/", StaticFiles(directory=BUILD, html=True))
                    origin = stack.enter_context(_loopback(app))
                    def interact(page, origin):
                        page.set_viewport_size({"width": 360, "height": 1500})
                        fonts = track_compiled_fonts(page, origin)
                        current = sign_in(page, origin, ROOT, TENANT, pw, login)
                        before = snapshot(restored)
                        with reply(page, origin, PATH, "GET") as status:
                            page.get_by_role("button", name="Check my Identity binding", exact=True).click()
                        assert (status.value.status == 200 and status.value.json()["can_withdraw"] is True
                                and "no-store" in status.value.headers.get("cache-control", ""))
                        with reply(page, origin, PATH+"/review", "GET") as preview:
                            page.get_by_role("button", name="Review my link withdrawal", exact=True).click()
                        assert preview.value.status == 200 and preview.value.json() == review
                        confirm = page.get_by_role("button", name="Confirm my link withdrawal", exact=True)
                        require_visible_review(page, confirm, ("Withdrawal review: 2 optional sessions will be retired",))
                        with reply(page, origin, PATH, "POST") as submit:
                            confirm.press("Enter")
                        assert submit.value.status == 503 and submit.value.request.post_data_json == {"review": review["review"]}
                        committed = snapshot(restored)
                        with reply(page, origin, PATH+"/receipt?review_id="+review["review"], "GET") as recover:
                            page.get_by_role("button", name="Check exact withdrawal receipt", exact=True).click()
                        assert recover.value.status == 200 and "no-store" in recover.value.headers.get("cache-control", "")
                        receipt = validate_receipt(recover.value.json(), TENANT, SUBJECT)
                        assert receipt["review"] == review["review"] and receipt["sessions"] == 2
                        after_read = snapshot(restored)
                        assert after_read == committed, (
                            "Receipt GET changed restored tables",
                            sorted(str(key) for key in committed.keys() | after_read.keys()
                                   if committed.get(key) != after_read.get(key)),
                        )
                        assert tuple(saved) == (*preflight, 200), ("Exact POST statuses", saved)
                        reconcile(before, committed, {fingerprint(pending), fingerprint(active)}, receipt, False)
                        require_visible_review(page, page.get_by_role("button", name="Check my Identity binding", exact=True),
                                               ("Identity withdrawal receipt: 2 optional sessions retired",))
                        sign_out(page, origin, ROOT, current, login)
                        new = sign_in(page, origin, ROOT, TENANT, pw, login)
                        with reply(page, origin, PATH, "GET") as status:
                            page.get_by_role("button", name="Check my Identity binding", exact=True).click()
                        assert status.value.status == 200 and status.value.json()["receipt"] == receipt
                        require_visible_review(page, page.get_by_role("button", name="Check my Identity binding", exact=True),
                                               ("Identity withdrawal receipt: 2 optional sessions retired",))
                        sign_out(page, origin, ROOT, new, login)
                        assert tuple(saved) == (*preflight, 200), ("Exact POST statuses", saved)
                        fonts()
                    run_local(ROOT, (origin,), interact, [200, 503, 200, 200, 200])
                assert login.resolve(operator) is not None and login.resolve(outsider) is not None
                assert login.resolve(foreign_sso) is not None and login.resolve(active) is None
                assert login.federated(TENANT, issuer.issuer, "fixture-external", int(time())+900) is None
                assert snapshot(source) == original_state
                assert snapshot(isolated_other) == other_baseline
                assert snapshot(partial) == partial_baseline
    print("Identity withdrawal: restricted synthetic restore, exact reconciliation, local sign-in, separate tenant and receipt passed; security=" + str(secured) + "; browser=" + str(browser))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", action="store_true")
    args = parser.parse_args()
    if args.browser:
        exercise(browser=True)
    else:
        for mode in (False, True):
            exercise(secured=mode)
