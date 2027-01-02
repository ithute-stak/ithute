"""Bounded, two-tenant local role reviews and historical receipt reads.

Only the actual product's local review endpoints are served on loopback. All
members, requests, grant changes and receipts are synthetic. No provider or
remote target, no external communication, production data, or live action.
"""
from contextlib import ExitStack
import json
from secrets import token_hex, token_urlsafe
from time import perf_counter, time
from unittest.mock import patch

from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from httpx import Client
import pyotp
from sqlalchemy import select, text

from ithute_security import create_app
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize
from ithute_shared.login.storage import accounts
from ithute_shared.security import ProductSecurity, initialize as initialize_security
from ithute_shared.security.storage import events, members, requests

from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .reviewed_workload import ROUNDS, evidence, measure_batches, reader_indices
from .security_batch_delta import reconcile_decisions
from .security_decision_browser import restricted
from .workload_archive import validate_partial_snapshot

ROOT = "/api/v1/security"
TENANTS = ("fixture-security-one", "fixture-security-two")
SIZE = 512
ROLES = {"observer": ["security.inspect"]}


def queue(tenant):
    return f"{ROOT}/tenants/{tenant}/security/requests"


def auth(token):
    return {"Authorization": "Bearer " + token}


def checked(response, status=200):
    if response.status_code != status:
        raise AssertionError(f"Unexpected Security response status {response.status_code}, expected {status}")
    return response


def reviewed_receipt(reply, expected):
    checked(reply)
    assert "no-store" in reply.headers["cache-control"]
    value = reply.json()
    assert set(value) == set(expected) | {"decided_at"}
    assert all(value[key] == expected[key] for key in expected)
    assert type(value["decided_at"]) is int and 0 < value["decided_at"] < expected["expires"]
    return value


def make_app(login, *, licensed=True):
    app = create_app(verify=login)
    ProductLicenses("security", {"fixture": {"security": ["request", "review"]}}, [
        Subscription(tenant, "fixture", "active", 0, int(time())+3600 if licensed else 1)
        for tenant in TENANTS], required={"guard.request": "request", "guard.review": "review"}).install(app)
    return app


def seed(source, *, client_factory=TestClient):
    initialize(source, "security")
    initialize_security(source, "security")
    factors = {}
    provider = lambda tenant, subject, reference: factors.get((tenant, subject, reference))
    security = ProductSecurity("security", source, secret=provider, roles=ROLES)
    login = ProductLogin("security", source, security=security, ttl=3600)
    actors, targets, history, pending = [[], []], [[], []], [[], []], [[], []]
    factor_time = int(time()) // 30 * 30 - 30
    for lane, tenant in enumerate(TENANTS):
        operator = {}
        for name, grants in (("maker",["guard.request"]), ("reviewer",["guard.review"]),
                             ("history-reader",["guard.review"])):
            password = token_urlsafe(24)
            login.provision(tenant, name, name, grants, password=password)
            secret = pyotp.random_base32()
            factors[(tenant,name,"fixture")] = secret
            security.enroll(tenant, name, "fixture")
            with patch("ithute_shared.security.time", return_value=factor_time):
                result = login.local(tenant, name, password, code=pyotp.TOTP(secret).at(factor_time))
            assert result is not None
            operator[name] = result["token"]
            assert login.resolve(result["token"]).permissions == frozenset(grants)
        actors[lane] = operator
        for i in range(ROUNDS):
            name = f"target-{i}"
            password = token_urlsafe(24)
            login.provision(tenant, name, name, ["security.read"], password=password)
            previous = i % 4 == 2
            if previous:
                with source.begin() as db:
                    key = db.scalar(select(accounts.c.id).filter_by(tenant=tenant, subject=name))
                    db.execute(members.insert().values(account=key, role="observer", permissions=ROLES["observer"], version=1))
            token = login.local(tenant, name, password)["token"]
            expected = {"security.read"} | ({"security.inspect"} if previous else set())
            assert login.resolve(token).permissions == frozenset(expected)
            targets[lane].append(dict(name=name, password=password, token=token, previous=previous,
                                      approval=i%2==0, role="" if previous else "observer"))
        # Rejected historical decisions remain valid read-only receipts. The
        # exact current roles of their historical targets are not inferred.
        at = int(time()) - 86400
        rows, audit = [], []
        for i in range(SIZE-ROUNDS):
            key = token_hex(16)
            stamp = at+i
            row = dict(id=key, tenant=tenant, requester="maker", target=f"past-target-{i}",
                       role="observer", permissions=ROLES["observer"], version=0,
                       expires=stamp+900, status="rejected")
            rows.append(row)
            for action, actor, when in (("role.requested","maker",stamp), ("role.rejected","history-reader",stamp+1)):
                audit.append(dict(tenant=tenant, at=when, action=action, actor=actor, target=row["target"], reference=key))
            history[lane].append(dict(row, product="security", reviewer="history-reader", decided_at=stamp+1))
        with source.begin() as db:
            db.execute(requests.insert(), rows)
            db.execute(events.insert(), audit)
    # Actual read-review-submit source API, distinct maker and reviewer. All
    # lifecycle proposals are issued only after the history is prepared.
    with client_factory(make_app(login)) as control:
        for lane, tenant in enumerate(TENANTS):
            proposal_url = queue(tenant).replace("/requests", "/role-proposals")
            for target in targets[lane]:
                maker = auth(actors[lane]["maker"])
                preview = checked(control.post(proposal_url, json={"subject": target["name"]}, headers=maker)).json()
                expected = dict(product="security", tenant=tenant, requester="maker", subject=target["name"],
                                current="observer" if target["previous"] else "",
                                version=int(target["previous"]), history=0)
                assert preview == dict(expected, catalog=ROLES)
                submission = dict(expected, role=target["role"], permissions=ROLES.get(target["role"], []))
                result = checked(control.post(proposal_url, json=submission, headers=maker)).json()
                key = result["id"]
                assert result == dict(submission,id=key,status="pending")
                pending[lane].append(key)
    with source.connect() as db:
        for lane, tenant in enumerate(TENANTS):
            for i, key in enumerate(pending[lane]):
                target = targets[lane][i]
                row = db.execute(select(requests).filter_by(id=key, tenant=tenant)).mappings().one()
                target["receipt"] = dict(product="security",tenant=tenant,reviewer="reviewer",
                    id=key,requester="maker",target=target["name"],role=target["role"],
                    permissions=ROLES.get(target["role"],[]),version=int(target["previous"]),
                    expires=row["expires"],status="approved" if target["approval"] else "rejected")
    return provider, actors, targets, history, pending


def exercise(reverse, *, client_factory=TestClient):
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored, other, plain, partial = [
            fresh("security_receipt_"+suffix) for suffix in ("source","restore","other","plain","partial")]
        for engine in (source, restored, other, plain, partial):
            stack.callback(engine.dispose)
        provider, actors, targets, history, pending = seed(source, client_factory=client_factory)
        baseline = snapshot(source)
        assert len(baseline[("product_login","security_requests")]) == 2*SIZE
        pg("pg_dump","-Fc","--schema=product_login","--exclude-table-data=product_login.security_events",
           "-f","security-partial.dump","security_receipt_source")
        pg("pg_restore","-e","-1","-d","security_receipt_partial","security-partial.dump")
        validate_partial_snapshot(baseline,snapshot(partial),("product_login","security_events"))
        pg("pg_dump","-Fc","--schema=product_login","-f","security-workload.dump","security_receipt_source")
        pg("pg_restore","-e","-1","-d","security_receipt_restore","security-workload.dump")
        assert snapshot(restored) == baseline
        # Plain Security local authentication still works; the unavailable
        # optional controls must not expose or execute any role decision.
        initialize(plain,"security")
        plain_login = ProductLogin("security",plain)
        password = token_urlsafe(24)
        plain_login.provision(TENANTS[0],"reviewer","reviewer",["guard.review"],password=password)
        plain_token = plain_login.local(TENANTS[0],"reviewer",password)["token"]
        with client_factory(make_app(plain_login)) as client:
            checked(client.get(ROOT+"/session",headers=auth(plain_token)))
            checked(client.get(queue(TENANTS[0])+f"/{pending[0][0]}/receipt",headers=auth(plain_token)),404)
            checked(client.post(queue(TENANTS[0])+f"/{pending[0][0]}/decision",
                                json={"approve":True},headers=auth(plain_token)),404)
        plain_login.logout(plain_token)
        assert plain_login.resolve(plain_token) is None
        initialize(other,"developer")
        other_login = ProductLogin("developer",other)
        other_login.provision(TENANTS[0],"reviewer","reviewer",["guard.review"],password=password)
        cross = other_login.local(TENANTS[0],"reviewer",password)["token"]
        with restored.begin() as db:
            db.exec_driver_sql("REVOKE CONNECT ON DATABASE security_receipt_partial FROM PUBLIC")
        runtime = stack.enter_context(restricted(restored))
        with runtime.connect() as db:
            assert not db.scalar(text("SELECT has_database_privilege(current_user,'security_receipt_partial','CONNECT')"))
        policy = ProductSecurity("security",runtime,roles=ROLES,secret=provider)
        login = ProductLogin("security",runtime,security=policy,ttl=3600)
        app = make_app(login)
        @app.middleware("http")
        async def unavailable(request,call_next):
            response = await call_next(request)
            if (request.method=="POST" and request.url.path.endswith("/decision")
                    and request.headers.get("x-fixture-unavailable")=="yes"):
                assert response.status_code==200
                return JSONResponse({"detail":"Synthetic reply unavailable"},status_code=503,
                                    headers={"Cache-Control":"private, no-store"})
            return response

        key = pending[0][0]
        decision = queue(TENANTS[0])+f"/{key}/decision"
        receipt = queue(TENANTS[0])+f"/{key}/receipt"
        with client_factory(app,raise_server_exceptions=False) as control:
            checked(control.get(receipt,headers=auth(actors[0]["reviewer"])),404)
            checked(control.post(decision,json={"approve":True},headers=auth(actors[0]["maker"])),403)
            checked(control.post(decision,json={"approve":True},headers=auth(targets[0][0]["token"])),403)
            checked(control.get(receipt,headers=auth(actors[1]["reviewer"])),403)
            checked(control.get(receipt,headers=auth(cross)),401)
            checked(control.get(receipt),401)
            checked(control.get(receipt,headers=auth(plain_token)),401)
            old = history[0][0]
            old_path = queue(TENANTS[0])+f"/{old['id']}/receipt"
            assert checked(control.get(old_path,headers=auth(actors[0]["history-reader"]))).json()==old
            checked(control.get(old_path,headers=auth(actors[0]["reviewer"])),404)
            with client_factory(make_app(login,licensed=False)) as denied:
                checked(denied.get(old_path,headers=auth(actors[0]["history-reader"])),403)
            assert snapshot(restored)==baseline
            with restored.begin() as db:
                db.exec_driver_sql("""CREATE FUNCTION product_login.fixture_workload_failure() RETURNS trigger
                    LANGUAGE plpgsql AS $$ BEGIN IF NEW.action IN ('role.approved','role.rejected')
                    THEN RAISE EXCEPTION 'synthetic late audit failure'; END IF; RETURN NEW; END $$""")
                db.exec_driver_sql("""CREATE TRIGGER fixture_workload_failure AFTER INSERT
                    ON product_login.security_events FOR EACH ROW
                    EXECUTE FUNCTION product_login.fixture_workload_failure()""")
            try:
                checked(control.post(decision,json={"approve":True},headers=auth(actors[0]["reviewer"])),500)
                assert snapshot(restored)==baseline
                checked(control.get(receipt,headers=auth(actors[0]["reviewer"])),404)
            finally:
                with restored.begin() as db:
                    db.exec_driver_sql("DROP TRIGGER fixture_workload_failure ON product_login.security_events")
                    db.exec_driver_sql("DROP FUNCTION product_login.fixture_workload_failure()")
        collected=[[],[]]
        selections={key:("reviewer",targets[lane][i]["approval"]) for lane in range(2)
                    for i,key in enumerate(pending[lane])}
        assert len(selections)==2*ROUNDS
        with _loopback(app) as origin, Client(base_url=origin,timeout=10,trust_env=False) as control:
            def write(lane,i):
                tenant=TENANTS[lane]
                target=targets[lane][i]
                path=queue(tenant)+f"/{pending[lane][i]}"
                headers=auth(actors[lane]["reviewer"])
                lost=i==lane  # deliberate committed unavailable approval and rejection
                with Client(base_url=origin,timeout=10,trust_env=False) as client:
                    start=perf_counter()
                    reply=client.post(path+"/decision",json={"approve":target["approval"]},
                                      headers=dict(headers,**{"x-fixture-unavailable":"yes"}) if lost else headers)
                    checked(reply,503 if lost else 200)
                    assert reply.json()==({"detail":"Synthetic reply unavailable"} if lost else {"status":target["receipt"]["status"]})
                    exact=reviewed_receipt(client.get(path+"/receipt",headers=headers),target["receipt"])
                    elapsed=(perf_counter()-start)*1000
                    collected[lane].append(exact)
                    return elapsed

            def read(lane,i):
                samples=[]
                with Client(base_url=origin,timeout=10,trust_env=False) as client:
                    for index in reader_indices(i,lane,len(history[lane])):
                        expected=history[lane][index]
                        start=perf_counter()
                        reply=client.get(queue(TENANTS[lane])+f"/{expected['id']}/receipt",
                                         headers=auth(actors[lane]["history-reader"]))
                        samples.append((perf_counter()-start)*1000)
                        assert checked(reply).json()==expected and "no-store" in reply.headers["cache-control"]
                return samples

            writes,reads=measure_batches(write,read,reverse=reverse)
            committed=snapshot(restored)
            approved=reconcile_decisions(baseline,committed,selections,collected[0]+collected[1])
            assert len(approved)==ROUNDS
            for lane,tenant in enumerate(TENANTS):
                for i,key in enumerate(pending[lane]):
                    target=targets[lane][i]
                    path=queue(tenant)+f"/{key}"
                    headers=auth(actors[lane]["reviewer"])
                    checked(control.post(path+"/decision",json={"approve":target["approval"]},headers=headers),409)
                    recovered=reviewed_receipt(control.get(path+"/receipt",headers=headers),target["receipt"])
                    assert recovered==next(r for r in collected[lane] if r["id"]==key)
                    checked(control.get(path+"/receipt",headers=auth(actors[lane]["history-reader"])),404)
                    checked(control.get(queue(TENANTS[1-lane])+f"/{key}/receipt",
                                        headers=auth(actors[1-lane]["reviewer"])),404)
                    checked(control.get(ROOT+"/session",headers=auth(target["token"])),
                            401 if target["approval"] else 200)
            assert snapshot(restored)==committed
            for lane,tenant in enumerate(TENANTS):
                for target in targets[lane]:
                    if target["approval"]:
                        reply=checked(control.post(ROOT+"/auth/login",json=dict(tenant=tenant,
                                      username=target["name"],password=target["password"])))
                        token=reply.json()["token"]
                    else:
                        token=target["token"]
                    grant=checked(control.get(ROOT+"/session",headers=auth(token))).json()
                    assert grant["tenant"]==tenant and grant["subject"]==target["name"]
                    expected={"security.read"} | ({"security.inspect"} if
                          (target["approval"] and target["role"]=="observer") or
                          (not target["approval"] and target["previous"]) else set())
                    assert set(grant["permissions"])==expected
                    checked(control.post(ROOT+"/auth/logout",headers=auth(token)))
                    checked(control.get(ROOT+"/session",headers=auth(token)),401)
                for token in actors[lane].values():
                    checked(control.post(ROOT+"/auth/logout",headers=auth(token)))
                    checked(control.get(ROOT+"/session",headers=auth(token)),401)
            assert snapshot(source)==baseline
        other_login.logout(cross)
        assert other_login.resolve(cross) is None
        report=evidence(writes,reads,reverse=reverse,secured=True)
        report.update(product="security",tenants=2,requests_per_tenant=SIZE,
                      historical_rejected_per_tenant=SIZE-ROUNDS,checked_approvals=ROUNDS,
                      checked_rejections=ROUNDS,checked_grants=ROUNDS//2,checked_withdrawals=ROUNDS//2,
                      committed_unavailable=2,unsecured_controls_fail_closed=True,
                      incomplete_archive_rejected=True,exact_reconciliation=True)
        print(json.dumps(report,sort_keys=True))
        assert report["within_bounds"],"Security reviewed workload exceeded declared bounds"


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    for reverse in (False,True):
        exercise(reverse)
