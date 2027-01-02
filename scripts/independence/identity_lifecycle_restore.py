"""Rehearse pre-issued Identity codes against a restricted disposable restore.

No connection options, existing data, issuer network or real contact channels.
All tokens/passwords are generated in-memory and are never printed or saved.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from secrets import token_hex, token_urlsafe
from threading import Barrier
from time import time
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

from ithute_identity import create_app
from ithute_shared import Lifecycle
from .fixture_login import configured_fixture_login
from ithute_shared.login import fingerprint, initialize
from ithute_shared.login.lifecycle import initialize as init_lifecycle, tickets
from ithute_shared.login.storage import accounts
from ithute_shared.security import ProductSecurity, initialize as init_security
from ithute_shared.security.storage import requests

from .identity_lifecycle_delta import validate_redemption
from .rehearse import disposable, snapshot

ROOT = "/api/v1/identity"
REDEEM = ROOT + "/auth/account/redeem"
TENANT, FOREIGN = "fixture-one", "fixture-two"
SUBJECT = "fixture-operator"


@contextmanager
def restricted(restored, secured):
    role, password = "identity_lifecycle_runtime", token_hex(32)
    with restored.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{password}'")
        db.exec_driver_sql("REVOKE CONNECT ON DATABASE lifecycle_source FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE lifecycle_restored TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA product_login TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA product_login TO {role}")
        # Account recovery changes only password state; registration inserts an
        # unprivileged account. Existing permissions and membership tables are
        # not writable by this fixture's runtime database role.
        db.exec_driver_sql(f"GRANT INSERT ON product_login.accounts TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (salt, digest, failures, retry) ON product_login.accounts TO {role}")
        db.exec_driver_sql(f"GRANT INSERT, DELETE ON product_login.sessions TO {role}")
        # PostgreSQL row locking for bounded expiry cleanup requires UPDATE on
        # at least one column; no blanket table UPDATE is granted.
        db.exec_driver_sql(f"GRANT UPDATE (expires) ON product_login.sessions TO {role}")
        db.exec_driver_sql(f"GRANT DELETE ON product_login.account_tickets TO {role}")
        if secured:
            db.exec_driver_sql(f"GRANT INSERT ON product_login.security_events TO {role}")
            db.exec_driver_sql(f"GRANT USAGE ON SEQUENCE product_login.security_events_id_seq TO {role}")
            db.exec_driver_sql(f"GRANT INSERT, DELETE ON product_login.security_devices TO {role}")
            db.exec_driver_sql(f"GRANT UPDATE (last_step, failures, retry) ON product_login.security_factors TO {role}")
            db.exec_driver_sql(f"GRANT UPDATE (status) ON product_login.security_requests TO {role}")
    runtime = create_engine(restored.url.set(username=role, password=password), hide_parameters=True)
    try:
        with runtime.connect() as db:
            assert db.scalar(text("SELECT current_user")) == role
            assert not db.scalar(text("SELECT rolsuper OR rolcreaterole OR rolcreatedb FROM pg_roles WHERE rolname=current_user"))
            assert not db.scalar(text("SELECT has_database_privilege(current_user, 'lifecycle_source', 'CONNECT')"))
            assert not db.scalar(text("SELECT has_schema_privilege(current_user, 'product_login', 'CREATE')"))
            for col in ("permissions", "tenant", "subject", "active", "issuer", "external_id", "username"):
                assert not db.scalar(text("SELECT has_column_privilege(current_user, 'product_login.accounts', :column, 'UPDATE')"), {"column": col})
            for name in ("deployment", "accounts", "account_tickets", "flows"):
                assert not db.scalar(text("SELECT has_table_privilege(current_user, :name, 'TRUNCATE')"), {"name": "product_login." + name})
            assert not db.scalar(text("SELECT has_table_privilege(current_user, 'product_login.account_tickets', 'INSERT')"))
            assert not db.scalar(text("SELECT has_table_privilege(current_user, 'product_login.accounts', 'DELETE')"))
            if secured:
                for table in ("security_members", "security_events"):
                    for privilege in ("UPDATE", "DELETE", "TRUNCATE"):
                        assert not db.scalar(text("SELECT has_table_privilege(current_user, :table, :privilege)"), {"table": "product_login." + table, "privilege": privilege})
        yield runtime
    finally:
        runtime.dispose()


@contextmanager
def late_failure(restored, purpose, secured):
    # For secured mode this fails at the last audit insert after ticket/account
    # and session updates. Otherwise fail on account insert (invitation) or
    # session deletion (recovery). Only disposable target DDL is modified.
    table, operation = (("security_events", "INSERT") if secured else
                        ("accounts", "INSERT") if purpose == "register" else ("sessions", "DELETE"))
    with restored.begin() as db:
        db.exec_driver_sql("CREATE FUNCTION product_login.fixture_lifecycle_failure() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'synthetic lifecycle persistence failure'; END $$")
        db.exec_driver_sql(f"CREATE TRIGGER fixture_lifecycle_failure AFTER {operation} ON product_login.{table} FOR EACH STATEMENT EXECUTE FUNCTION product_login.fixture_lifecycle_failure()")
    try:
        yield
    finally:
        with restored.begin() as db:
            db.exec_driver_sql(f"DROP TRIGGER fixture_lifecycle_failure ON product_login.{table}")
            db.exec_driver_sql("DROP FUNCTION product_login.fixture_lifecycle_failure()")


def exercise(secured, *, client_factory=TestClient):
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored = fresh("lifecycle_source"), fresh("lifecycle_restored")
        for engine in (source, restored):
            stack.callback(engine.dispose)
        initialize(source, "identity")
        init_lifecycle(source, "identity")
        provider, otp = None, None
        if secured:
            import pyotp
            seed = pyotp.random_base32()
            otp = pyotp.TOTP(seed)
            provider = lambda tenant, subject, ref: seed if (tenant, subject, ref) == (TENANT, SUBJECT, "fixture-factor") else None
            init_security(source, "identity")
        initial = configured_fixture_login("identity", source, security=ProductSecurity("identity", source, secret=provider) if secured else None)
        password, other_password, newcomer_password, recovered_password = (token_urlsafe(24) for _ in range(4))
        for scope, secret in ((TENANT, password), (FOREIGN, other_password)):
            initial.provision(scope, SUBJECT, "operator", ["identity.read"], password=secret)
        if secured:
            initial.security.enroll(TENANT, SUBJECT, "fixture-factor")
        # Stable fixture OTP time only: session and ticket expiry retain real time.
        factor_time = 1_800_000_000
        with patch("ithute_shared.security.time", return_value=factor_time):
            android = initial.local(TENANT, "operator", password, code=otp.at(factor_time) if secured else None, device="android")["token"]
        with patch("ithute_shared.security.time", return_value=factor_time + 30):
            linux = initial.local(TENANT, "operator", password, code=otp.at(factor_time + 30) if secured else None, device="linux")["token"]
        other = initial.local(FOREIGN, "operator", other_password)["token"]
        if secured:
            # Two controlled prior pending records with the same subject in
            # different tenants; recovery must cancel only the selected one.
            with source.begin() as db:
                for scope, ref in ((TENANT, "pending-current"), (FOREIGN, "pending-foreign")):
                    db.execute(requests.insert().values(id=ref, tenant=scope, requester=SUBJECT,
                        target="fixture-peer", role="reviewer", permissions=["identity.read"],
                        version=0, expires=int(time())+600, status="pending"))
        issuer = Lifecycle(initial)
        invite = issuer.invite(TENANT, "newcomer")
        recover = issuer.recover(TENANT, SUBJECT)
        issuer.invite(FOREIGN, "newcomer")
        issuer.recover(FOREIGN, SUBJECT)
        with patch("ithute_shared.login.lifecycle.time", return_value=int(time())-901):
            expired = issuer.invite(TENANT, "expired-fixture")
        baseline = snapshot(source)
        pg("pg_dump", "-Fc", "--schema=product_login", "-f", "identity-lifecycle.dump", "lifecycle_source")
        pg("pg_restore", "-e", "-1", "-d", "lifecycle_restored", "identity-lifecycle.dump")
        assert baseline == snapshot(restored)
        with restricted(restored, secured) as runtime:
            login = configured_fixture_login("identity", runtime, security=ProductSecurity("identity", runtime, secret=provider) if secured else None)
            app = create_app(verify=login, lifecycle=Lifecycle(login))
            assert login.resolve(android).tenant == TENANT and login.resolve(linux).tenant == TENANT
            outsider = login.resolve(other)
            assert outsider.tenant == FOREIGN
            with client_factory(app) as client:
                assert client.get(ROOT+"/auth/methods").json()["lifecycle"] is True
                assert client.post(ROOT+"/auth/account/invite", json={}).status_code == 404
                assert client.post(ROOT+"/auth/account/recover", json={}).status_code == 404
                result = client.post(REDEEM, json=dict(tenant=TENANT, purpose="register", token=expired, password=newcomer_password))
                assert result.status_code == 400 and expired not in result.text
                assert snapshot(restored) == baseline
                # Both actual restored outstanding codes: wrong scope and late
                # rollback before exactly one of two concurrent claims wins.
                for purpose, code, secret in (("register", invite, newcomer_password), ("recover", recover, recovered_password)):
                    payload = dict(tenant=TENANT, purpose=purpose, token=code, password=secret)
                    before = snapshot(restored)
                    for incorrect in (dict(payload, tenant=FOREIGN), dict(payload, purpose="recover" if purpose=="register" else "register")):
                        result = client.post(REDEEM, json=incorrect)
                        assert result.status_code == 400 and code not in result.text and secret not in result.text
                    with late_failure(restored, purpose, secured):
                        result = client.post(REDEEM, json=payload)
                        assert result.status_code == 503 and result.json() == {"detail": "Account result unavailable"}
                        assert result.headers["cache-control"] == "no-store"
                        assert snapshot(restored) == before
                    barrier = Barrier(2)
                    def claim(_):
                        with client_factory(app) as contender:
                            barrier.wait(timeout=10)
                            response = contender.post(REDEEM, json=payload)
                            assert code not in response.text and secret not in response.text
                            assert response.headers["cache-control"] == "no-store"
                            return response.status_code
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        statuses = sorted(pool.map(claim, range(2)))
                    assert statuses == [204, 400], "Unexpected concurrent redeemed status"
                    committed = snapshot(restored)
                    account_id = validate_redemption(before, committed, fingerprint(code), purpose, secured)
                    assert client.post(REDEEM, json=payload).status_code == 400
                    assert snapshot(restored) == committed and snapshot(source) == baseline
                    assert login.resolve(other) == outsider
                    with runtime.connect() as db:
                        row = db.execute(select(accounts).filter_by(id=account_id)).one()
                        assert row.tenant == TENANT and row.active
                        assert db.execute(select(tickets.c.digest).filter_by(digest=fingerprint(code))).first() is None
                    if purpose == "register":
                        assert row.permissions == [] and login.resolve(android) is not None and login.resolve(linux) is not None
                        received = client.post(ROOT+"/auth/login", json=dict(tenant=TENANT, username="newcomer", password=newcomer_password))
                        assert received.status_code == 200
                        token = received.json()["token"]
                        assert login.resolve(token).permissions == frozenset()
                        assert client.post(ROOT+"/auth/logout", headers={"Authorization": "Bearer "+token}).status_code == 200
                        assert login.resolve(token) is None
                    else:
                        assert row.subject == SUBJECT and row.permissions == ["identity.read"]
                        assert login.resolve(android) is None and login.resolve(linux) is None
                        for prior in (android, linux):
                            assert client.get(ROOT+"/session", headers={"Authorization": "Bearer "+prior}).status_code == 401
                        assert client.post(ROOT+"/auth/login", json=dict(tenant=TENANT, username="operator", password=password)).status_code == 401
                        body = dict(tenant=TENANT, username="operator", password=recovered_password)
                        if secured:
                            with patch("ithute_shared.security.time", return_value=factor_time+30):
                                assert client.post(ROOT+"/auth/login", json=body).status_code == 401
                                assert client.post(ROOT+"/auth/login", json=dict(body, code=otp.at(factor_time+30))).status_code == 401
                            body["code"] = otp.at(factor_time+60)
                        with patch("ithute_shared.security.time", return_value=factor_time+60):
                            received = client.post(ROOT+"/auth/login", json=body)
                        assert received.status_code == 200
                        token = received.json()["token"]
                        grant = login.resolve(token)
                        assert (grant.subject, grant.tenant, grant.permissions) == (SUBJECT, TENANT, frozenset({"identity.read"}))
                        assert client.post(ROOT+"/auth/logout", headers={"Authorization": "Bearer "+token}).status_code == 200
                        assert login.resolve(token) is None
                assert login.resolve(other) == outsider
                assert snapshot(source) == baseline
                assert client.post(ROOT+"/auth/logout", headers={"Authorization": "Bearer "+other}).status_code == 200
                assert login.resolve(other) is None
    print("Identity restricted restored invitation and recovery: rollback, race, exact reconciliation, separate tenant and fresh sign-in passed; security=" + str(secured))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    for mode in (False, True):
        exercise(mode)
