"""Actual local Identity registration/recovery workload on a disposable restore.

Every account and credential is synthetic. Raw codes, passwords and session
tokens stay in memory; the temporary archive contains only synthetic stored
state and is confined to rehearse.disposable(). No issuer, communication,
real account operation, configuration override or production connection.
"""
from contextlib import ExitStack
import json
from secrets import token_hex, token_urlsafe
from time import perf_counter, time
from unittest.mock import patch

from fastapi.responses import JSONResponse
from httpx import Client
from sqlalchemy import text

from ithute_identity import create_app
from ithute_shared import Lifecycle
from ithute_shared.login import ProductLogin, fingerprint, initialize
from ithute_shared.login.lifecycle import initialize as init_lifecycle, tickets
from ithute_shared.login.storage import accounts
from ithute_shared.security import ProductSecurity, initialize as init_security
from ithute_shared.security.storage import members, requests

from .identity_batch_delta import reconcile
from .identity_lifecycle_restore import restricted, late_failure
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .reviewed_workload import ROUNDS, READS_PER_BATCH, evidence, measure_batches
from .workload_archive import validate_partial_snapshot

ROOT = "/api/v1/identity"
REDEEM = ROOT + "/auth/account/redeem"
TENANTS = ("fixture-identity-one", "fixture-identity-two")
SIZE = 512
READERS = READS_PER_BATCH
ROLES = {"observer": ["identity.inspect"]}


def auth(token):
    return {"Authorization": "Bearer " + token}


def checked(response, status=200):
    if response.status_code != status:
        raise AssertionError(f"Unexpected Identity response status {response.status_code}, expected {status}")
    return response


def profile(tenant):
    return ROOT + "/tenants/" + tenant + "/account"


def check_profile(response, tenant, subject, *, enrolled):
    body = checked(response).json()
    assert "no-store" in response.headers["cache-control"]
    assert body == dict(version=1, product="identity", tenant=tenant, subject=subject,
        method="password", password_enabled=True, sso_enabled=False, mfa_enrolled=enrolled,
        organisation_enabled=False, recovery_enabled=True)


def seed(source, secured):
    initialize(source, "identity")
    init_lifecycle(source, "identity")
    factors = {}
    provider = lambda tenant, subject, ref: factors.get((tenant, subject, ref))
    if secured:
        init_security(source, "identity")
    security = ProductSecurity("identity", source, secret=provider, roles=ROLES) if secured else None
    login = ProductLogin("identity", source, security=security, ttl=3600)
    issuer = Lifecycle(login, lifetime=3600)
    factor_time = int(time()) // 30 * 30 - 60
    writers, readers = [[], []], [[], []]
    # Retired synthetic directory records remain non-sign-inable, while
    # representative active recovery and profile actors use actual password
    # hashing, account lifecycle and (when enabled) enrolled factors.
    inactive_count = SIZE - (ROUNDS // 2 + READERS)
    for lane, tenant in enumerate(TENANTS):
        with source.begin() as db:
            db.execute(accounts.insert(), [
                dict(id=token_hex(16), tenant=tenant, subject=f"retired-{i}",
                     username=f"retired-{i}", permissions=[], active=False,
                     salt=None, digest=None, issuer=None, external_id=None,
                     failures=0, retry=0)
                for i in range(inactive_count)])
        def actor(name, grants, *, second=False, prior_role=False):
            password = token_urlsafe(24)
            login.provision(tenant, name, name, grants, password=password)
            otp = None
            if secured:
                import pyotp
                ref = "fixture-factor"
                factor = pyotp.random_base32()
                factors[(tenant, name, ref)] = factor
                security.enroll(tenant, name, ref)
                otp = pyotp.TOTP(factor)
                if prior_role:
                    from sqlalchemy import select
                    with source.begin() as db:
                        account = db.scalar(select(accounts.c.id).filter_by(tenant=tenant, subject=name))
                        db.execute(members.insert().values(account=account, role="observer",
                            permissions=ROLES["observer"], version=1))
            expected = frozenset(grants) | (frozenset(ROLES["observer"]) if secured and prior_role else frozenset())
            issued = []
            for i in range(2 if second else 1):
                with patch("ithute_shared.security.time", return_value=factor_time + i * 30):
                    result = login.local(tenant, name, password, code=otp.at(factor_time + i * 30) if otp else None)
                assert result is not None
                token = result["token"]
                grant = login.resolve(token)
                assert grant and (grant.tenant, grant.subject, grant.permissions) == (tenant, name, expected)
                issued.append(token)
            return dict(name=name, tokens=issued, otp=otp, expected_permissions=sorted(expected))
        for i in range(READERS):
            readers[lane].append(actor(f"reader-{i}", ["identity.read"], prior_role=i == 0))
        for i in range(ROUNDS):
            if i % 2:
                subject = f"recover-{i}"
                row = actor(subject, ["identity.read"], second=True)
                if secured:
                    # Independent prior pending authority involving each
                    # recovering subject; the same subject names occur in
                    # both tenants to exercise scoped cancellation.
                    with source.begin() as db:
                        db.execute(requests.insert().values(id=token_hex(16), tenant=tenant,
                            requester=subject, target=f"reader-{i % READERS}", role="reviewer",
                            permissions=["identity.read"], version=0, expires=int(time())+3600, status="pending"))
                row["purpose"] = "recover"
            else:
                row = dict(name=f"invite-{i}", purpose="register", tokens=[], otp=None)
            row["replacement"] = token_urlsafe(24)
            writers[lane].append(row)
    # Issue only after all active actors have signed in. Unselected historical
    # invitations must remain present; no raw code is retained for those.
    for lane, tenant in enumerate(TENANTS):
        for i in range(READERS):
            issuer.invite(tenant, f"pending-history-{i}")
        for row in writers[lane]:
            code = (issuer.invite(tenant, row["name"]) if row["purpose"] == "register"
                    else issuer.recover(tenant, row["name"]))
            row["payload"] = dict(tenant=tenant, purpose=row["purpose"], token=code, password=row["replacement"])
            # Lookup only the synthetic code's fingerprint (never the code).
            with source.connect() as db:
                from sqlalchemy import select
                row["subject"] = db.scalar(select(tickets.c.subject).filter_by(digest=fingerprint(code)))
                assert row["subject"]
    return provider, factor_time, writers, readers


def exercise(secured, reverse):
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored, partial, cross = [fresh("lifecycle_" + key) for key in
                                             ("source", "restored", "partial", "cross")]
        for engine in (source, restored, partial, cross):
            stack.callback(engine.dispose)
        provider, factor_time, writers, readers = seed(source, secured)
        baseline = snapshot(source)
        assert len(baseline[("product_login", "accounts")]) == 2 * SIZE
        assert len(baseline[("product_login", "account_tickets")]) == 2 * (ROUNDS + READERS)
        selected = {fingerprint(r["payload"]["token"]): r["purpose"] for lane in writers for r in lane}
        assert len(selected) == 2 * ROUNDS
        pg("pg_dump", "-Fc", "--schema=product_login", "--exclude-table-data=product_login.account_tickets",
           "-f", "incomplete-identity.dump", "lifecycle_source")
        pg("pg_restore", "-e", "-1", "-d", "lifecycle_partial", "incomplete-identity.dump")
        validate_partial_snapshot(baseline, snapshot(partial), ("product_login", "account_tickets"))
        pg("pg_dump", "-Fc", "--schema=product_login", "-f", "identity-workload.dump", "lifecycle_source")
        pg("pg_restore", "-e", "-1", "-d", "lifecycle_restored", "identity-workload.dump")
        assert snapshot(restored) == baseline and snapshot(source) == baseline

        initialize(cross, "developer")
        other = ProductLogin("developer", cross)
        password = token_urlsafe(24)
        other.provision(TENANTS[0], "reader-0", "reader-0", ["identity.read"], password=password)
        cross_token = other.local(TENANTS[0], "reader-0", password)["token"]
        with restored.begin() as db:
            db.exec_driver_sql("REVOKE CONNECT ON DATABASE lifecycle_partial, lifecycle_cross FROM PUBLIC")
        runtime = stack.enter_context(restricted(restored, secured))
        with runtime.connect() as db:
            for name in ("lifecycle_partial", "lifecycle_cross"):
                assert not db.scalar(text("SELECT has_database_privilege(current_user, :name, 'CONNECT')"), {"name": name})
        policy = ProductSecurity("identity", runtime, secret=provider, roles=ROLES) if secured else None
        login = ProductLogin("identity", runtime, security=policy, ttl=3600)
        app = create_app(verify=login, lifecycle=Lifecycle(login, lifetime=3600))

        @app.middleware("http")
        async def unavailable(request, call_next):
            response = await call_next(request)
            if (request.url.path == REDEEM and request.method == "POST"
                    and request.headers.get("x-fixture-unavailable") == "yes"):
                assert response.status_code == 204
                return JSONResponse({"detail": "Synthetic reply unavailable"}, status_code=503,
                                    headers={"Cache-Control": "no-store"})
            return response

        with _loopback(app) as origin, Client(base_url=origin, timeout=10, trust_env=False) as control:
            assert checked(control.get(ROOT + "/auth/methods")).json() == {
                "local": True, "security": secured, "sso": False, "lifecycle": True}
            for lane, tenant in enumerate(TENANTS):
                reader = readers[lane][0]
                check_profile(control.get(profile(tenant), headers=auth(reader["tokens"][0])),
                              tenant, reader["name"], enrolled=secured)
                checked(control.get(profile(TENANTS[1-lane]), headers=auth(reader["tokens"][0])), 403)
                checked(control.get(profile(tenant)), 401)
                for row in writers[lane]:
                    for token in row["tokens"]:
                        check_profile(control.get(profile(tenant), headers=auth(token)), tenant, row["name"], enrolled=secured)
            checked(control.get(profile(TENANTS[0]), headers=auth(cross_token)), 401)
            checked(control.post(ROOT+"/auth/account/invite", json={}), 404)
            checked(control.post(ROOT+"/auth/account/recover", json={}), 404)
            first = writers[0][0]["payload"]
            checked(control.post(REDEEM, json=dict(first, tenant=TENANTS[1])), 400)
            checked(control.post(REDEEM, json=dict(first, purpose="recover")), 400)
            with late_failure(restored, "register", secured):
                reply = checked(control.post(REDEEM, json=first), 503)
                assert reply.json() == {"detail": "Account result unavailable"}
            assert snapshot(restored) == baseline

            def write(lane, i):
                row = writers[lane][i]
                # One registration and one recovery have a committed but
                # unavailable reply. The exact account state and fresh
                # sign-in establish the result without resubmitting.
                lost = (lane == 0 and i == 0) or (lane == 1 and i == 1)
                with Client(base_url=origin, timeout=10, trust_env=False) as client:
                    start = perf_counter()
                    reply = client.post(REDEEM, json=row["payload"],
                                        headers={"x-fixture-unavailable": "yes"} if lost else {})
                    elapsed = (perf_counter()-start)*1000
                    checked(reply, 503 if lost else 204)
                    assert "no-store" in reply.headers["cache-control"]
                    if lost:
                        assert reply.json() == {"detail": "Synthetic reply unavailable"}
                    else:
                        assert not reply.content
                    assert row["payload"]["token"] not in reply.text and row["replacement"] not in reply.text
                    return elapsed

            def read(lane, i):
                tenant = TENANTS[lane]
                result = []
                with Client(base_url=origin, timeout=10, trust_env=False) as client:
                    for j in range(READERS):
                        row = readers[lane][(j+i) % READERS]
                        start = perf_counter()
                        reply = client.get(profile(tenant), headers=auth(row["tokens"][0]))
                        result.append((perf_counter()-start)*1000)
                        check_profile(reply, tenant, row["name"], enrolled=secured)
                return result

            writes, reads = measure_batches(write, read, reverse=reverse)
            committed = snapshot(restored)
            accounts_by_scope = reconcile(baseline, committed, selected, secured=secured)
            assert len(accounts_by_scope) == 2 * ROUNDS
            # A recorded 503 is never retried to establish success. A fresh
            # sign-in proves the intended account exists and uses replacement
            # credentials. Later replay is a distinct negative assertion.
            for lane, tenant in enumerate(TENANTS):
                for row in writers[lane]:
                    for token in row["tokens"]:
                        checked(control.get(ROOT+"/session", headers=auth(token)), 401)
                    payload = dict(tenant=tenant, username=row["name"], password=row["replacement"])
                    enrolled = secured and row["purpose"] == "recover"
                    if enrolled:
                        checked(control.post(ROOT+"/auth/login", json=payload), 401)
                        payload["code"] = row["otp"].at(factor_time+60)
                    with patch("ithute_shared.security.time", return_value=factor_time+60):
                        reply = checked(control.post(ROOT+"/auth/login", json=payload))
                    token = reply.json()["token"]
                    check_profile(control.get(profile(tenant), headers=auth(token)), tenant, row["subject"], enrolled=enrolled)
                    grant = checked(control.get(ROOT+"/session", headers=auth(token))).json()
                    assert grant["subject"] == row["subject"] and grant["tenant"] == tenant
                    assert grant["permissions"] == ([] if row["purpose"] == "register" else ["identity.read"])
                    checked(control.get(profile(TENANTS[1-lane]), headers=auth(token)), 403)
                    checked(control.post(ROOT+"/auth/logout", headers=auth(token)))
                    checked(control.get(ROOT+"/session", headers=auth(token)), 401)
            replay_state = snapshot(restored)
            for lane in writers:
                for row in lane:
                    checked(control.post(REDEEM, json=row["payload"]), 400)
            assert snapshot(restored) == replay_state
            for lane, tenant in enumerate(TENANTS):
                for reader in readers[lane]:
                    token = reader["tokens"][0]
                    check_profile(control.get(profile(tenant), headers=auth(token)), tenant, reader["name"], enrolled=secured)
                    grant = checked(control.get(ROOT+"/session", headers=auth(token))).json()
                    assert grant["permissions"] == reader["expected_permissions"]
                    checked(control.post(ROOT+"/auth/logout", headers=auth(token)))
                    checked(control.get(ROOT+"/session", headers=auth(token)), 401)
            assert snapshot(source) == baseline
        other.logout(cross_token)
        assert other.resolve(cross_token) is None
        report = evidence(writes, reads, reverse=reverse, secured=secured)
        report.update(product="identity", tenants=2, historical_accounts_per_tenant=SIZE,
                      active_profile_readers_per_tenant=READERS, historical_tickets_per_tenant=READERS,
                      checked_invitations=ROUNDS, checked_recoveries=ROUNDS, committed_unavailable=2,
                      incomplete_archive_rejected=True, exact_reconciliation=True)
        print(json.dumps(report, sort_keys=True))
        assert report["within_bounds"], "Identity redemption/profile workload exceeded declared bounds"


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    for secured in (False, True):
        for reverse in (False, True):
            exercise(secured, reverse)
