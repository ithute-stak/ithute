"""Complete local applicant onboarding against a disposable, restricted restore.

No connection/credential arguments, provider discovery, communications,
payments, subscriptions or real customer data. The plan adapter is synthetic.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from secrets import token_hex, token_urlsafe
from threading import Barrier
from time import time
from uuid import uuid4

from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from ithute_customer_operations import create_app, storage as m
from ithute_customer_operations.service import Customers, Plan
from ithute_customer_operations.application_identity import creation_reference
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize
from ithute_shared.security import ProductSecurity, initialize as controls
from .fixture_login import configured_fixture_login, fixture_login
from .rehearse import disposable, snapshot
from .measure_tenant_sessions import _loopback
from .customer_request_restore import BUILD, PRODUCT, ROOT, verified

PREFIX = "customer_onboarding"
FIELDS = dict(company_name="Synthetic onboarding", plan_code="business", terms_accepted=True)
TABLES = {name: (PRODUCT, name) for name in ("applications", "audit", "trial_requests", "notifications")}
PROFILE_TABLE = (PRODUCT, "customer_profiles")
PROFILE_FIELDS = dict(country="Lesotho", billing_email="fixture@example.com", phone="fixture-contact",
                      city="Maseru", tax_number="synthetic-tax", address_line1="Synthetic street")


def path(tenant):
    return f"{ROOT}/tenants/{tenant}/application"


def only_added(before, after, table):
    original, updated = set(before[table]), set(after[table])
    assert original <= updated and len(updated - original) == 1
    return json.loads(next(iter(updated - original)))


def creation_delta(before, after, receipt):
    assert before.keys() == after.keys()
    changed = {TABLES["applications"], TABLES["audit"]}
    for table in before.keys() - changed:
        assert before[table] == after[table], table
    app = only_added(before, after, TABLES["applications"])
    event = only_added(before, after, TABLES["audit"])
    assert (app["tenant_id"], app["applicant"], app["company_name"], app["plan_code"],
            app["status"], app["reviewer"], app["reason"], app["decided_at"]) == (
        receipt["tenant_id"], receipt["applicant"], receipt["company_name"],
        receipt["plan_code"], "pending", None, None, None)
    assert (event["tenant_id"], event["actor_user_id"], event["action"],
            event["resource_type"], event["resource_id"], event["id"]) == (
        receipt["tenant_id"], receipt["applicant"], "customer.application.create",
        "application", receipt["tenant_id"], receipt["submission_reference"])


def approval_delta(before, after, receipt, reviewer):
    assert before.keys() == after.keys()
    for table in before.keys() - set(TABLES.values()):
        assert before[table] == after[table], table
    apps = TABLES["applications"]
    removed, = set(before[apps]) - set(after[apps])
    added, = set(after[apps]) - set(before[apps])
    old, new = json.loads(removed), json.loads(added)
    assert old["status"] == "pending" and old["reviewer"] is None
    assert new["decided_at"] and old["decided_at"] is None
    assert new == dict(old, status="approved", reviewer=str(reviewer),
                       decided_at=new["decided_at"])
    assert (new["tenant_id"], new["applicant"], new["plan_code"]) == (
        receipt["tenant_id"], receipt["applicant"], receipt["plan_code"])
    event = only_added(before, after, TABLES["audit"])
    trial = only_added(before, after, TABLES["trial_requests"])
    notice = only_added(before, after, TABLES["notifications"])
    assert (event["tenant_id"], event["actor_user_id"], event["action"],
            event["resource_type"], event["resource_id"]) == (
        receipt["tenant_id"], str(reviewer), "customer.application.approved",
        "application", receipt["tenant_id"])
    assert (trial["tenant_id"], trial["plan_code"], trial["period_days"]) == (
        receipt["tenant_id"], receipt["plan_code"], receipt["trial_days"])
    assert (notice["tenant_id"], notice["user_id"], notice["category"], notice["message"]) == (
        receipt["tenant_id"], receipt["applicant"], "onboarding", "Application approved")


def profile_delta(before, after, receipt, changes):
    assert before.keys() == after.keys()
    for table in before.keys() - {PROFILE_TABLE, TABLES["audit"]}:
        assert before[table] == after[table], table
    removed, = set(before[PROFILE_TABLE]) - set(after[PROFILE_TABLE])
    added, = set(after[PROFILE_TABLE]) - set(before[PROFILE_TABLE])
    old, new = json.loads(removed), json.loads(added)
    assert new == dict(old, **changes, updated_at=new["updated_at"])
    assert new["id"] == receipt["profile_id"] and new["tenant_id"] == receipt["tenant_id"]
    assert all(new[k] == v for k,v in receipt["profile"].items())
    event = only_added(before, after, TABLES["audit"])
    assert (event["tenant_id"], event["actor_user_id"], event["action"],
            event["resource_type"], event["id"]) == (
        receipt["tenant_id"], receipt["actor_id"], "customer.profile.update.reviewed",
        "customer_profile", receipt["audit_id"])
    reference, digest = event["resource_id"].split(":")
    assert reference == receipt["request_id"] and len(digest) == 64


@contextmanager
def restricted(engine):
    role, password = "customer_onboarding_fixture", token_hex(32)
    with engine.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB NOINHERIT PASSWORD '{password}'")
        db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {PREFIX}_source, {PREFIX}_auth, {PREFIX}_cross, {PREFIX}_partial FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE {PREFIX}_restored TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA {PRODUCT} TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA {PRODUCT} TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (tenant_id) ON {PRODUCT}.accounts TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (status,reviewer,reason,decided_at) ON {PRODUCT}.applications TO {role}")
        for table in TABLES:
            db.exec_driver_sql(f"GRANT INSERT ON {PRODUCT}.{table} TO {role}")
        db.exec_driver_sql(f"GRANT INSERT ON {PRODUCT}.customer_profiles TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (billing_email,phone,address_line1,address_line2,city,country,company_registration_number,tax_number,updated_at) ON {PRODUCT}.customer_profiles TO {role}")
    runtime = create_engine(engine.url.set(username=role, password=password), hide_parameters=True)
    try:
        with runtime.connect() as db:
            assert db.scalar(text("SELECT current_user")) == role
            assert not db.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user"))
            assert not db.scalar(text("SELECT has_schema_privilege(current_user,:schema,'CREATE')"), {"schema": PRODUCT})
            for suffix in ("source", "auth", "cross", "partial"):
                assert not db.scalar(text("SELECT has_database_privilege(current_user,:db,'CONNECT')"), {"db": PREFIX+"_"+suffix})
            for table in (*TABLES, "customer_profiles"):
                for permission in ("DELETE", "TRUNCATE"):
                    assert not db.scalar(text("SELECT has_table_privilege(current_user,:t,:p)"), {"t": PRODUCT+"."+table, "p": permission})
            for table, columns in (("applications", ("applicant", "company_name", "plan_code", "tenant_id")),
                                   ("customer_profiles", ("id", "tenant_id", "created_at"))):
                for column in columns:
                    assert not db.scalar(text("SELECT has_column_privilege(current_user,:t,:c,'UPDATE')"), {"t": PRODUCT+"."+table, "c": column})
        yield runtime
    finally:
        runtime.dispose()


class Plans:
    def __init__(self, tenants):
        self.tenants, self.offline, self.days, self.calls = tenants, False, 21, 0

    def __call__(self, tenant, code):
        self.calls += 1
        if self.offline:
            raise OSError("Synthetic plan provider unavailable")
        if tenant in self.tenants and code == "business":
            return Plan(tenant, code, True, False, self.days)
        return None


def app(engine, login, tenants, plans, *, licensed=True, browser=False, loss_state=None):
    def unused(*_):
        raise AssertionError("Unrelated provider requested")
    api = create_app(verify=login, service=Customers(sessionmaker(engine), plans, unused, unused))
    ProductLicenses(PRODUCT, {"local": {PRODUCT: ["read", "apply", "review", "profile"]}},
        [Subscription(str(t), "local", "active" if licensed else "canceled", 0, int(time())+1800)
         for t in tenants],
        required={"customer.read": "read", "customer.apply": "apply", "platform.owner": "review", "billing.manage": "profile"}).install(api)

    @api.middleware("http")
    async def lost_reply(request, call_next):
        response = await call_next(request)
        if (request.method == "POST" and request.url.path.endswith(("/application/request", "/profile/review"))
                and response.status_code == 200 and (browser or request.headers.get("x-fixture-lost") == "yes")):
            if loss_state is not None:
                loss_state.append(1)
            return JSONResponse({"detail": "Synthetic unavailable reply"}, status_code=503,
                                headers={"Cache-Control": "private, no-store"})
        return response

    if browser:
        api.mount("/", StaticFiles(directory=BUILD, html=True), name="web")
    return api


def run(secured, *, browser=False, client_factory=TestClient):
    assert not (secured and browser)
    with disposable() as (fresh, pg):
        engines = [fresh(PREFIX+"_"+part) for part in ("source", "restored", "auth", "cross", "partial")]
        source, restored, auth, cross, partial = engines
        try:
            m.initialize(source)
            initialize(auth, PRODUCT)
            initialize(cross, "hardware")
            org, foreign, race = (uuid4() for _ in range(3))
            tenants = (org, foreign, race)
            plans = Plans(tenants)
            with sessionmaker(source).begin() as db:
                db.add_all(m.Account(tenant_id=t) for t in tenants)
            seed, security = None, None
            if secured:
                import pyotp
                controls(auth, PRODUCT)
                seed = pyotp.random_base32()
                security = ProductSecurity(PRODUCT, auth, secret=lambda *_: seed)
            login = configured_fixture_login(PRODUCT, auth, security=security)
            actors = {}
            for name, tenant, permissions in (
                ("applicant", org, ["customer.apply", "customer.read"]),
                ("reviewer", org, ["platform.owner", "customer.read"]),
                ("peer", org, ["customer.apply", "customer.read"]),
                ("apply_only", org, ["customer.apply"]),
                ("read_only", org, ["customer.read"]),
                ("legacy", foreign, ["customer.apply", "customer.read"]),
                ("legacy_reviewer", foreign, ["platform.owner", "customer.read"]),
                ("racer", race, ["customer.apply", "customer.read"]),
                ("profile_editor", org, ["billing.manage", "customer.read"]),
                ("profile_peer", org, ["billing.manage", "customer.read"]),
            ):
                subject, password = uuid4(), token_urlsafe(24)
                login.provision(str(tenant), str(subject), name, permissions, password=password)
                if secured:
                    security.enroll(str(tenant), str(subject), "fixture")
                actors[name] = (tenant, subject, password)
            other = ProductLogin("hardware", cross)
            other_password = token_urlsafe(24)
            other.provision(str(org), str(uuid4()), "cross", ["hardware.read"], password=other_password)
            cross_token = other.local(str(org), "cross", other_password)["token"]
            cross_header = {"Authorization": "Bearer " + cross_token}

            def signin(client, name):
                tenant, actor, password = actors[name]
                result = fixture_login(client, ROOT+"/auth/login",
                    dict(tenant=str(tenant), username=name, password=password), seed=seed)
                token = result.json()["token"]
                resolved = login.resolve(token)
                assert (resolved.tenant, resolved.subject) == (str(tenant), str(actor))
                return {"Authorization": "Bearer " + token}

            # Preserve and verify one legacy application and local trial; the
            # new route must not retroactively attest the legacy random event.
            with client_factory(app(source, login, tenants, plans)) as client:
                legacy = signin(client, "legacy")
                legacy_reviewer = signin(client, "legacy_reviewer")
                profile_editor = signin(client, "profile_editor")
                assert client.patch(f"{ROOT}/tenants/{org}/profile", headers=profile_editor, json=PROFILE_FIELDS).status_code == 200
                assert client.post(path(foreign), headers=legacy, json=FIELDS).status_code == 201
                assert client.put(path(foreign)+"/decision", headers=legacy_reviewer,
                    json={"status":"approved"}).status_code == 200
                previous = verified(client.get(path(foreign)+"/request", headers=legacy))
                assert previous["status"] == "approved" and previous["trial_days"] == 21
                assert previous["submission_verified"] is False and previous["submission_reference"] is None
            before = snapshot(source)
            pg("pg_dump", "-Fc", "--schema="+PRODUCT, "-f", "onboarding.dump", PREFIX+"_source")
            pg("pg_restore", "-e", "-1", "-d", PREFIX+"_restored", "onboarding.dump")
            assert snapshot(restored) == before
            pg("pg_dump", "-Fc", "--schema="+PRODUCT, "--exclude-table-data="+PRODUCT+".audit",
               "-f", "incomplete.dump", PREFIX+"_source")
            pg("pg_restore", "-e", "-1", "-d", PREFIX+"_partial", "incomplete.dump")
            incomplete = snapshot(partial)
            assert incomplete.keys() == before.keys()
            for table in before:
                assert incomplete[table] == ([] if table == TABLES["audit"] else before[table])
            with client_factory(app(partial, login, tenants, plans)) as client:
                assert client.get(path(foreign)+"/request", headers=legacy).status_code == 409
                assert client.post(path(foreign)+"/request", headers=legacy, json=FIELDS).status_code == 409
            assert snapshot(partial) == incomplete
            scope = path(org)+"/request"

            with restricted(restored) as runtime:
                if browser:
                    from .customer_onboarding_browser import exercise_browser, exercise_profile_browser
                    losses = []
                    with _loopback(app(runtime, login, tenants, plans, browser=True, loss_state=losses)) as origin:
                        def after_pending(receipt):
                            creation_delta(before, snapshot(restored), receipt)
                            return snapshot(restored)
                        def after_approval(pending_snapshot, receipt):
                            approval_delta(pending_snapshot, snapshot(restored), receipt, actors["reviewer"][1])
                        exercise_browser(origin, org, actors["applicant"][2], actors["reviewer"][2],
                                         login, plans, after_pending, after_approval)
                        before_profile = snapshot(restored)
                        result = exercise_profile_browser(origin, org, actors["profile_editor"][2], login)
                        profile_delta(before_profile, snapshot(restored), result, {"city":"Hlotse"})
                    assert losses == [1,1]
                    with client_factory(app(runtime, login, tenants, plans)) as client:
                        for headers in (legacy, legacy_reviewer, profile_editor):
                            assert client.post(ROOT+"/auth/logout", headers=headers).status_code == 200
                else:
                    with client_factory(app(runtime, login, tenants, plans), raise_server_exceptions=False) as client:
                        hs = {name: signin(client, name) for name in
                              ("applicant", "reviewer", "peer", "apply_only", "read_only", "racer", "profile_peer")}
                        hs["profile_editor"] = profile_editor
                        applicant, reviewer = hs["applicant"], hs["reviewer"]
                        initial = verified(client.get(scope, headers=applicant))
                        assert initial == {"status":"not_submitted", "tenant_id":str(org), "applicant":str(actors["applicant"][1])}
                        for header in (reviewer, hs["apply_only"], hs["read_only"], legacy):
                            assert client.get(scope, headers=header).status_code == 403
                            assert client.post(scope, headers=header, json=FIELDS).status_code == 403
                        assert client.get(scope, headers=cross_header).status_code in (401,403)
                        with client_factory(app(runtime, login, tenants, plans, licensed=False)) as denied:
                            assert denied.get(scope, headers=applicant).status_code == 403
                            assert denied.post(scope, headers=applicant, json=FIELDS).status_code == 403
                        assert verified(client.get(path(foreign)+"/request", headers=legacy)) == previous
                        assert client.post(path(foreign)+"/request", headers=legacy, json=FIELDS).status_code == 409
                        plans.offline = True
                        assert client.post(scope, headers=applicant, json=FIELDS).status_code == 503
                        assert verified(client.get(scope, headers=applicant)) == initial
                        plans.offline = False
                        with restored.begin() as db:
                            db.exec_driver_sql(f"ALTER TABLE {PRODUCT}.audit ADD CONSTRAINT synthetic_onboarding_failure CHECK (resource_id <> '{org}') NOT VALID")
                        assert client.post(scope, headers=applicant, json=FIELDS).status_code == 409
                        assert snapshot(restored) == before
                        assert verified(client.get(scope, headers=applicant)) == initial
                        with restored.begin() as db:
                            db.exec_driver_sql(f"ALTER TABLE {PRODUCT}.audit DROP CONSTRAINT synthetic_onboarding_failure")
                        assert client.post(scope, headers={**applicant, "x-fixture-lost":"yes"}, json=FIELDS).status_code == 503
                        plans.offline = True
                        calls = plans.calls
                        pending = verified(client.get(scope, headers=applicant))
                        assert pending["status"] == "pending" and pending["trial_days"] is None
                        assert pending["submission_reference"] == str(creation_reference(org, actors["applicant"][1], FIELDS["company_name"], FIELDS["plan_code"]))
                        assert pending["submission_verified"]
                        created = snapshot(restored)
                        creation_delta(before, created, pending)
                        assert verified(client.post(scope, headers=applicant, json=FIELDS)) == pending
                        assert plans.calls == calls
                        assert client.post(scope, headers=applicant, json=dict(FIELDS, company_name="Changed")).status_code == 409
                        assert client.get(scope, headers=hs["peer"]).status_code == 404
                        assert client.post(scope, headers=hs["peer"], json=FIELDS).status_code == 404
                        assert client.get(path(org)+"/review", headers=applicant).status_code == 403
                        assert snapshot(restored) == created

                        plans.offline = False
                        proposal = verified(client.get(path(org)+"/review", headers=reviewer))
                        assert proposal["trial_days"] == 21
                        plans.days = 30
                        assert client.post(path(org)+"/review", headers=reviewer,
                            json=dict(proposal,status="approved")).status_code == 409
                        assert snapshot(restored) == created
                        plans.days = 21
                        verified(client.post(path(org)+"/review", headers=reviewer,
                                             json=dict(proposal,status="approved")))
                        plans.offline = True
                        calls = plans.calls
                        approved = verified(client.get(scope, headers=applicant))
                        assert approved["status"] == "approved" and approved["trial_days"] == 21
                        assert approved["submission_reference"] == pending["submission_reference"]
                        assert verified(client.post(scope, headers=applicant, json=FIELDS)) == approved
                        assert plans.calls == calls
                        decided = snapshot(restored)
                        approval_delta(created, decided, approved, actors["reviewer"][1])

                        plans.offline = False
                        barrier = Barrier(2)
                        def competing(_):
                            with client_factory(app(runtime, login, tenants, plans)) as competitor:
                                barrier.wait(timeout=10)
                                return verified(competitor.post(path(race)+"/request", headers=hs["racer"], json=FIELDS))
                        with ThreadPoolExecutor(max_workers=2) as pool:
                            first, second = list(pool.map(competing, range(2)))
                        assert first == second and first["status"] == "pending"
                        stable = snapshot(restored)
                        creation_delta(decided, stable, first)

                        profile_path = f"{ROOT}/tenants/{org}/profile/review"
                        editor = hs["profile_editor"]
                        assert client.get(profile_path,headers=applicant).status_code == 403
                        assert client.get(profile_path,headers=legacy).status_code == 403
                        assert client.get(profile_path,headers=cross_header).status_code in (401,403)
                        review = verified(client.get(profile_path,headers=editor))
                        assert review["revision"] == 1 and review["profile_id"]
                        assert all(review["profile"][key] == value for key,value in PROFILE_FIELDS.items())
                        body = dict(request_id=str(uuid4()), review_token=review["review_token"],
                                    changes={"city":"Hlotse","phone":None})
                        with restored.begin() as db:
                            db.exec_driver_sql(f"ALTER TABLE {PRODUCT}.audit ADD CONSTRAINT synthetic_profile_failure CHECK (action <> 'customer.profile.update.reviewed') NOT VALID")
                        assert client.post(profile_path,headers=editor,json=body).status_code == 409
                        assert snapshot(restored) == stable
                        assert client.get(profile_path+"/receipt",headers=editor,params={"request_id":body["request_id"]}).status_code == 404
                        with restored.begin() as db:
                            db.exec_driver_sql(f"ALTER TABLE {PRODUCT}.audit DROP CONSTRAINT synthetic_profile_failure")
                        assert client.post(profile_path,headers={**editor,"x-fixture-lost":"yes"},json=body).status_code == 503
                        profile = verified(client.get(profile_path+"/receipt",headers=editor,params={"request_id":body["request_id"]}))
                        assert profile["profile_id"] == review["profile_id"] and profile["revision"] == 2
                        assert profile["profile"] == dict(review["profile"],city="Hlotse",phone=None)
                        changed_profile = snapshot(restored)
                        profile_delta(stable,changed_profile,profile,body["changes"])
                        assert verified(client.post(profile_path,headers=editor,json=body)) == profile
                        assert client.get(profile_path+"/receipt",headers=hs["profile_peer"],params={"request_id":body["request_id"]}).status_code == 404
                        assert client.post(profile_path,headers=hs["profile_peer"],json=body).status_code == 409
                        assert client.post(profile_path,headers=editor,json=dict(body,changes={"city":"Other"})).status_code == 409
                        assert snapshot(restored) == changed_profile
                        latest = verified(client.get(profile_path,headers=editor))
                        barrier2 = Barrier(2)
                        candidates = [dict(request_id=str(uuid4()),review_token=latest["review_token"],changes={"city": city})
                                      for city in ("Leribe","Mafeteng")]
                        def profile_race(proposal):
                            with client_factory(app(runtime,login,tenants,plans)) as competitor:
                                barrier2.wait(timeout=10)
                                result = competitor.post(profile_path,headers=editor,json=proposal)
                                return result.status_code, result.json()
                        with ThreadPoolExecutor(max_workers=2) as pool:
                            outcomes = list(pool.map(profile_race,candidates))
                        assert sorted(status for status,_ in outcomes) == [200,409]
                        winner = next(payload for status,payload in outcomes if status==200)
                        changes = next(p["changes"] for p in candidates if p["request_id"]==winner["request_id"])
                        profile_delta(changed_profile,snapshot(restored),winner,changes)
                        assert client.get(profile_path+"/receipt",headers=editor,params={"request_id":body["request_id"]}).status_code == 409

                        for headers in (*hs.values(), legacy, legacy_reviewer):
                            assert client.post(ROOT+"/auth/logout", headers=headers).status_code == 200
                            assert login.resolve(headers["Authorization"].split()[1]) is None
                assert snapshot(source) == before
                other.logout(cross_token)
                assert other.resolve(cross_token) is None
        finally:
            for engine in engines:
                engine.dispose()
    print("Customer onboarding restored:", "compiled Chromium" if browser else ("Security on" if secured else "Security off"),
          "exact application, independent trial request, original source unchanged; no activation")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", action="store_true")
    args = parser.parse_args()
    if args.browser:
        run(False, browser=True)
    else:
        run(False)
        run(True)
