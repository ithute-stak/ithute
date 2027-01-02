"""Disposable restored Security review, decision and read-only receipt rehearsals.

All credentials are random, memory-only fixtures. No customer data, provider,
real command, external network or database connection is accepted.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from pathlib import Path
from secrets import token_hex, token_urlsafe
from threading import Barrier
from time import time
from unittest.mock import patch

import pyotp
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from ithute_security import create_app
from ithute_shared.licensing import ProductLicenses, Subscription
from .fixture_login import configured_fixture_login
from ithute_shared.login import ProductLogin, initialize
from ithute_shared.security import ProductSecurity, initialize as initialize_security

from .browser_controls import (activate, enter_field, reply, require_visible_review,
                               run_local, sign_out, track_compiled_fonts, verify_compiled_fonts)
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .security_decision_delta import verify_decision

ROOT = "/api/v1/security"
TENANT, FOREIGN = "synthetic", "separate"
QUEUE = f"{ROOT}/tenants/{TENANT}/security/requests"
FOREIGN_QUEUE = QUEUE.replace(TENANT, FOREIGN)
PROPOSAL = QUEUE.replace("requests", "role-proposals")
BUILD = Path(__file__).resolve().parents[2] / "products/security/frontend/build/web"


@contextmanager
def restricted(engine):
    role, password = "security_receipt_fixture", token_hex(32)
    with engine.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{password}'")
        db.exec_driver_sql("REVOKE CONNECT ON DATABASE security_receipt_source, security_receipt_other, security_receipt_plain FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE security_receipt_restore TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA product_login TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA product_login TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (failures, retry) ON product_login.accounts TO {role}")
        db.exec_driver_sql(f"GRANT INSERT, DELETE ON product_login.sessions, product_login.security_devices, product_login.security_members TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (expires) ON product_login.sessions TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (last_step, failures, retry) ON product_login.security_factors TO {role}")
        db.exec_driver_sql(f"GRANT INSERT, UPDATE (status) ON product_login.security_requests TO {role}")
        db.exec_driver_sql(f"GRANT INSERT ON product_login.security_events TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SEQUENCE product_login.security_events_id_seq TO {role}")
    runtime = create_engine(engine.url.set(username=role, password=password), hide_parameters=True)
    try:
        with runtime.connect() as db:
            assert db.scalar(text("SELECT current_user")) == role
            assert not db.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user"))
            assert not db.scalar(text("SELECT has_schema_privilege(current_user, 'product_login', 'CREATE')"))
            for database in ("security_receipt_source", "security_receipt_other", "security_receipt_plain"):
                assert not db.scalar(text("SELECT has_database_privilege(current_user, :db, 'CONNECT')"), {"db": database})
            for privilege in ("UPDATE", "DELETE", "TRUNCATE"):
                assert not db.scalar(text("SELECT has_table_privilege(current_user, 'product_login.security_events', :p)"), {"p": privilege})
            assert not db.scalar(text("SELECT has_column_privilege(current_user, 'product_login.accounts', 'permissions', 'UPDATE')"))
            assert not db.scalar(text("SELECT has_column_privilege(current_user, 'product_login.security_requests', 'target', 'UPDATE')"))
        yield runtime
    finally:
        runtime.dispose()


def run(browser=True, *, client_factory=TestClient):
    if not __debug__:
        raise RuntimeError("Assertions required")
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored, other_auth, plain_auth = [
            fresh("security_receipt_" + suffix) for suffix in ("source", "restore", "other", "plain")]
        for engine in (source, restored, other_auth, plain_auth):
            stack.callback(engine.dispose)
        passwords = {name: token_urlsafe(24) for name in
                     ("maker", "reviewer", "peer", "foreign", "unverified", "member", "browser-staff")}
        factors = {name: pyotp.random_base32() for name in ("maker", "reviewer", "peer", "foreign")}
        base_step = int(time()) // 30 * 30
        steps = {name: base_step - 60 for name in factors}
        roles = {"observer": ["security.inspect"]}
        def policy(engine):
            return ProductSecurity("security", engine, roles=roles,
                                   secret=lambda tenant, subject, ref: factors.get(subject))
        initialize(source, "security")
        initialize_security(source, "security")
        security = policy(source)
        original = configured_fixture_login("security", source, security=security)
        for name, password in passwords.items():
            tenant = FOREIGN if name == "foreign" else TENANT
            grants = (["guard.request"] if name == "maker" else
                      ["guard.review"] if name in ("reviewer", "peer", "unverified") else
                      ["guard.request", "guard.review"] if name == "foreign" else ["security.read"])
            original.provision(tenant, name, name, grants, password=password)
            if name in factors:
                security.enroll(tenant, name, "fixture")
        original.provision(FOREIGN, "member", "member", ["security.read"], password=token_urlsafe(24))
        initialize(other_auth, "developer")
        other = ProductLogin("developer", other_auth)
        other.provision(TENANT, "reviewer", "reviewer", ["developer.read"], password=passwords["reviewer"])
        cross = other.local(TENANT, "reviewer", passwords["reviewer"])["token"]
        initialize(plain_auth, "security")
        plain = configured_fixture_login("security", plain_auth)
        plain.provision(TENANT, "reviewer", "reviewer", ["guard.review"], password=passwords["reviewer"])
        plain_token = plain.local(TENANT, "reviewer", passwords["reviewer"])["token"]

        def credentials(name):
            return dict(tenant=FOREIGN if name == "foreign" else TENANT,
                        username=name, password=passwords[name])

        def headers(token):
            return {"Authorization": "Bearer " + token}

        def next_code(name):
            steps[name] += 30
            at = steps[name]
            return at, pyotp.TOTP(factors[name]).at(at)

        def login_fixture(client, name):
            payload = credentials(name)
            if name in factors:
                at, code = next_code(name)
                with patch("ithute_shared.security.time", return_value=at):
                    response = client.post(ROOT + "/auth/login", json=payload | {"code": code})
            else:
                response = client.post(ROOT + "/auth/login", json=payload)
            assert response.status_code == 200
            return response.json()["token"]

        def make_app(login, *, licensed=True, lose=False):
            app = create_app(verify=login)
            ProductLicenses("security", {"fixture": {"security": ["review"]}}, [
                Subscription(scope, "fixture", "active", 0, int(time()) + 1800 if licensed else 1)
                for scope in (TENANT, FOREIGN)], required={"guard.review": "review"}).install(app)
            if lose:
                @app.middleware("http")
                async def unavailable(request, call_next):
                    response = await call_next(request)
                    if (request.method == "POST" and request.url.path.startswith(QUEUE + "/")
                            and request.url.path.endswith("/decision") and response.status_code == 200):
                        committed.append(200)
                        return JSONResponse({"detail": "Synthetic reply unavailable"}, status_code=503,
                                            headers={"Cache-Control": "private, no-store"})
                    return response
            return app

        def propose(client, who, *, target="member", role="observer", queue=QUEUE):
            response = client.post(queue, json={"subject": target, "role": role}, headers=headers(who))
            assert response.status_code == 201
            return response.json()["id"]

        def decide(client, key, who, approval, *, queue=QUEUE):
            return client.post(f"{queue}/{key}/decision", json={"approve": approval}, headers=headers(who))

        def receipt(client, key, who, *, queue=QUEUE):
            return client.get(f"{queue}/{key}/receipt", headers=headers(who))

        with client_factory(make_app(original)) as client:
            tokens = {name: login_fixture(client, name) for name in passwords}
            prior = propose(client, tokens["maker"])
            assert decide(client, prior, tokens["reviewer"], False).status_code == 200
            expected_prior = receipt(client, prior, tokens["reviewer"]).json()
            foreign = propose(client, tokens["foreign"], queue=FOREIGN_QUEUE)
            key = propose(client, tokens["maker"])
        baseline = snapshot(source)
        pg("pg_dump", "-Fc", "--schema=product_login", "-f", "security-receipt.dump", "security_receipt_source")
        pg("pg_restore", "-e", "-1", "-d", "security_receipt_restore", "security-receipt.dump")
        assert snapshot(restored) == baseline

        with client_factory(make_app(plain)) as client:
            assert receipt(client, prior, plain_token).status_code == 404

        with restricted(restored) as runtime:
            login = configured_fixture_login("security", runtime, security=policy(runtime))
            app = make_app(login)
            with client_factory(app, raise_server_exceptions=False) as client:
                assert receipt(client, prior, tokens["reviewer"]).json() == expected_prior
                assert receipt(client, key, tokens["reviewer"]).status_code == 404
                assert receipt(client, foreign, tokens["reviewer"]).status_code == 404
                assert receipt(client, prior, tokens["peer"]).status_code == 404
                assert receipt(client, prior, tokens["foreign"]).status_code == 403
                assert receipt(client, prior, tokens["foreign"], queue=FOREIGN_QUEUE).status_code == 404
                for name in ("maker", "member", "unverified"):
                    assert receipt(client, prior, tokens[name]).status_code == 403
                assert receipt(client, prior, cross).status_code == 401
                assert client.get(f"{QUEUE}/{prior}/receipt").status_code == 401
                assert receipt(client, "invalid", tokens["reviewer"]).status_code == 404
                with client_factory(make_app(login, licensed=False)) as unlicensed:
                    assert receipt(unlicensed, prior, tokens["reviewer"]).status_code == 403
                assert snapshot(restored) == baseline

                # Late audit failure occurs after the actual role/status/session writes.
                with restored.begin() as db:
                    db.exec_driver_sql("""CREATE FUNCTION product_login.fixture_decision_failure()
                      RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
                      IF NEW.action IN ('role.approved', 'role.rejected') THEN
                        RAISE EXCEPTION 'synthetic late audit failure';
                      END IF; RETURN NEW; END $$""")
                    db.exec_driver_sql("""CREATE TRIGGER fixture_decision_failure AFTER INSERT ON
                      product_login.security_events FOR EACH ROW EXECUTE FUNCTION
                      product_login.fixture_decision_failure()""")
                try:
                    assert decide(client, key, tokens["reviewer"], True).status_code == 500
                    assert snapshot(restored) == baseline
                    assert receipt(client, key, tokens["reviewer"]).status_code == 404
                finally:
                    with restored.begin() as db:
                        db.exec_driver_sql("DROP TRIGGER fixture_decision_failure ON product_login.security_events")
                        db.exec_driver_sql("DROP FUNCTION product_login.fixture_decision_failure()")
                barrier = Barrier(2)
                def race(name, approve):
                    with client_factory(app) as contender:
                        barrier.wait(timeout=10)
                        response = decide(contender, key, tokens[name], approve)
                        return name, approve, response.status_code
                with ThreadPoolExecutor(max_workers=2) as executor:
                    a = executor.submit(race, "reviewer", True)
                    b = executor.submit(race, "peer", False)
                    outcomes = [a.result(timeout=30), b.result(timeout=30)]
                assert sorted(status for _, _, status in outcomes) == [200, 409]
                (winner,) = [(name, approve) for name, approve, status in outcomes if status == 200]
                who, approval = winner
                result = receipt(client, key, tokens[who])
                assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
                verify_decision(baseline, snapshot(restored), result.json(), who, approve=approval)
                loser = "peer" if who == "reviewer" else "reviewer"
                state = snapshot(restored)
                assert receipt(client, key, tokens[loser]).status_code == 404
                assert decide(client, key, tokens[who], approval).status_code == 409
                assert receipt(client, prior, tokens["reviewer"]).json() == expected_prior
                assert snapshot(restored) == state and snapshot(source) == baseline

            if not browser:
                print("Security restored restricted decision race, rollback, exact receipt scope and whole-store reconciliation passed")
                return

            committed = []
            browser_app = make_app(login, lose=True)
            verify_compiled_fonts(BUILD)
            browser_app.mount("/", StaticFiles(directory=BUILD, html=True))
            origin = stack.enter_context(_loopback(browser_app))
            browser_result = {}

            def sign_in_mfa(page, name):
                page.goto(origin)
                activate(page, "Sign in to this product").click()
                fields = page.locator("flt-semantics input, flt-semantics textarea")
                fields.nth(3).wait_for(state="visible")
                at, code = next_code(name)
                for index, value in enumerate((TENANT, name, passwords[name], code)):
                    enter_field(page, fields.nth(index), value, obscured=index >= 2)
                with patch("ithute_shared.security.time", return_value=at):
                    with reply(page, origin, ROOT + "/session", "GET") as session:
                        with reply(page, origin, ROOT + "/auth/login", "POST") as signin:
                            page.get_by_role("button", name="Sign in", exact=True).click()
                        assert signin.value.status == 200
                    assert session.value.status == 200 and session.value.json()["subject"] == name
                token = signin.value.json()["token"]
                assert login.resolve(token).subject == name
                return token

            def exercise(page, _origin):
                fonts = track_compiled_fonts(page, origin)
                maker = sign_in_mfa(page, "maker")
                activate(page, "Request a role change").click()
                field = page.locator("flt-semantics input, flt-semantics textarea").first
                enter_field(page, field, "browser-staff", obscured=False)
                with reply(page, origin, PROPOSAL, "POST") as preview:
                    activate(page, "Check assignment").click()
                assert preview.value.status == 200
                details = preview.value.json()
                assert details["subject"] == "browser-staff" and details["current"] == ""
                activate(page, "Choose observer").click()
                with reply(page, origin, PROPOSAL, "POST") as submitted:
                    activate(page, "Submit for review").click()
                assert submitted.value.status == 200
                proposal = submitted.value.json()
                assert proposal["subject"] == "browser-staff" and proposal["role"] == "observer"
                assert proposal["permissions"] == ["security.inspect"]
                request_id = proposal["id"]
                sign_out(page, origin, ROOT, maker, login)
                reviewer = sign_in_mfa(page, "reviewer")
                with reply(page, origin, QUEUE, "GET") as pending:
                    activate(page, "Review role requests").click()
                assert pending.value.status == 200
                assert [r["id"] for r in pending.value.json()] == [request_id]
                activate(page, "Approve").click()
                confirm = activate(page, "Confirm approval")
                visible = ["Account · browser-staff", "Requested by · maker", "Assign role · observer",
                           "security.inspect", "Request ID · " + request_id]
                require_visible_review(page, confirm, visible)
                before = snapshot(restored)
                with reply(page, origin, f"{QUEUE}/{request_id}/decision", "POST") as response:
                    confirm.click()
                assert response.value.status == 503
                assert response.value.request.post_data_json == {"approve": True}
                check = activate(page, "Check stored decision receipt")
                require_visible_review(page, check, [
                    "Decision unconfirmed. Check the stored receipt before trying again.",
                    "Decision sent · approve", *visible])
                with reply(page, origin, f"{QUEUE}/{request_id}/receipt", "GET") as proof:
                    check.click()
                assert proof.value.status == 200 and "no-store" in proof.value.headers["cache-control"]
                evidence = proof.value.json()
                saved = snapshot(restored)
                verify_decision(before, saved, evidence, "reviewer", approve=True)
                assert committed == [200] and login.resolve(tokens["browser-staff"]) is None
                require_visible_review(page, activate(page, "Close receipt check"), [
                    "Stored historical decision verified.", "Recorded decision · approved",
                    "Reviewed by · reviewer", *visible])
                sign_out(page, origin, ROOT, reviewer, login)
                fresh_reviewer = sign_in_mfa(page, "reviewer")
                activate(page, "Look up a decision receipt").click()
                field = page.locator("flt-semantics input, flt-semantics textarea").first
                enter_field(page, field, request_id, obscured=False)
                before_read = snapshot(restored)
                with reply(page, origin, f"{QUEUE}/{request_id}/receipt", "GET") as fresh_proof:
                    activate(page, "Check stored decision receipt").click()
                assert fresh_proof.value.status == 200 and fresh_proof.value.json() == evidence
                require_visible_review(page, activate(page, "Close receipt check"), [
                    "Recorded decision · approved", "Reviewed by · reviewer", *visible])
                assert snapshot(restored) == before_read and committed == [200]
                fonts()
                sign_out(page, origin, ROOT, fresh_reviewer, login)
                browser_result.update(evidence=evidence, id=request_id)

            run_local(ROOT, (origin,), exercise, [200, 200, 200, 200, 200, 503, 200, 200, 200])
            # After a subsequent withdrawal the older approval remains historical.
            with client_factory(app) as client:
                elevated = login_fixture(client, "browser-staff")
                assert "security.inspect" in login.resolve(elevated).permissions
                withdraw = propose(client, tokens["maker"], target="browser-staff", role="")
                before = snapshot(restored)
                assert decide(client, withdraw, tokens["reviewer"], True).status_code == 200
                value = receipt(client, withdraw, tokens["reviewer"])
                assert value.status_code == 200
                verify_decision(before, snapshot(restored), value.json(), "reviewer", approve=True)
                assert login.resolve(elevated) is None
                current = login_fixture(client, "browser-staff")
                assert "security.inspect" not in login.resolve(current).permissions
                after = snapshot(restored)
                assert receipt(client, browser_result["id"], tokens["reviewer"]).json() == browser_result["evidence"]
                assert receipt(client, browser_result["id"], tokens["peer"]).status_code == 404
                assert snapshot(restored) == after and snapshot(source) == baseline
            print("Security compiled review, committed lost reply, fresh historical receipt and withdrawal passed; whole-store reconciliation and isolation verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--http-only", action="store_true")
    run(not parser.parse_args().http_only)
