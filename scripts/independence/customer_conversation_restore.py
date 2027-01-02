"""Reviewed local support conversation acceptance on disposable restored PostgreSQL.

All identities, public discussion and notes are synthetic. No DB/host
arguments; no transport, provider, external messages or payments.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
from secrets import token_hex, token_urlsafe
from threading import Barrier
from time import time
from uuid import UUID, uuid4

from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from ithute_customer_operations import create_app, storage as m
from ithute_customer_operations.service import Customers
from ithute_customer_operations.ticket_conversation import audit_identity, message_identity
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize
from ithute_shared.security import ProductSecurity, initialize as controls
from .customer_request_restore import BUILD, payload, request_path, verified
from .measure_tenant_sessions import _loopback
from .fixture_login import configured_fixture_login, fixture_login
from .rehearse import disposable, snapshot

PRODUCT = "customer_operations"
ROOT = "/api/v1/" + PRODUCT
NAMES = ("source", "restore", "auth", "cross", "partial")
PREFIX = "customer_conversation_"
MUTABLE = {name: (PRODUCT, name) for name in ("support_tickets", "support_ticket_messages", "audit")}


def path(tenant):
    return f"{ROOT}/tenants/{tenant}/ticket-conversation"


def app(engine, login, tenants, *, staff=None, licensed=True, staff_licensed=True, browser=False):
    def unused(*_):
        raise AssertionError("Unrelated provider called")
    def directory(tenant, subject):
        if staff is None:
            raise AssertionError("Unrelated staff provider called")
        return (tenant, subject) == staff
    api = create_app(verify=login, service=Customers(sessionmaker(engine), unused, unused, directory))
    entitlements = ["read", "review"] if staff_licensed else ["read"]
    ProductLicenses(PRODUCT, {"local": {PRODUCT: entitlements}},
        [Subscription(str(org), "local", "active" if licensed else "canceled", 0, int(time()) + 1800)
         for org in tenants], required={"customer.read": "read", "platform.owner": "review"}).install(api)

    @api.middleware("http")
    async def lost_reply(request, call_next):
        response = await call_next(request)
        if (request.method == "POST" and request.url.path.endswith("/ticket-conversation")
                and response.status_code == 200 and (browser or request.headers.get("x-fixture-lost") == "yes")):
            return JSONResponse({"detail": "Synthetic unavailable reply"}, status_code=503,
                                headers={"Cache-Control": "private, no-store"})
        return response
    if browser:
        api.mount('/', StaticFiles(directory=BUILD, html=True), name='web')
    return api


@contextmanager
def restricted(engine):
    role, password = "conversation_fixture", token_hex(32)
    with engine.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB NOINHERIT PASSWORD '{password}'")
        for name in NAMES:
            if name != "restore":
                db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {PREFIX}{name} FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE {PREFIX}restore TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA {PRODUCT} TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA {PRODUCT} TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (tenant_id) ON {PRODUCT}.accounts TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (status, updated_at, closed_at) ON {PRODUCT}.support_tickets TO {role}")
        for name in ("support_ticket_messages", "audit"):
            db.exec_driver_sql(f"GRANT INSERT ON {PRODUCT}.{name} TO {role}")
    runtime = create_engine(engine.url.set(username=role, password=password), hide_parameters=True)
    try:
        with runtime.connect() as db:
            assert db.scalar(text("SELECT current_user")) == role
            assert not db.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user"))
            assert not db.scalar(text("SELECT has_schema_privilege(current_user,:s,'CREATE')"), {"s": PRODUCT})
            for name in NAMES:
                if name != "restore":
                    assert not db.scalar(text("SELECT has_database_privilege(current_user,:d,'CONNECT')"),
                                         {"d": PREFIX+name})
            for name in MUTABLE:
                for permission in ("DELETE", "TRUNCATE"):
                    assert not db.scalar(text("SELECT has_table_privilege(current_user,:t,:p)"),
                                         {"t": PRODUCT+"."+name, "p": permission})
            for name in ("audit", "support_ticket_messages"):
                assert not db.scalar(text("SELECT has_table_privilege(current_user,:t,'UPDATE')"),
                                     {"t": PRODUCT+"."+name})
            for column in ("tenant_id", "created_by_user_id", "assigned_to_user_id", "description", "priority"):
                assert not db.scalar(text("SELECT has_column_privilege(current_user,:t,:c,'UPDATE')"),
                                     {"t": PRODUCT+".support_tickets", "c": column})
        yield runtime
    finally:
        runtime.dispose()


def review(client, url, headers, number, *, offset=0):
    return verified(client.get(url, headers=headers, params={"number": number, "offset": offset}))


def action(row, verb, body):
    return dict(ticket_number=row["ticket_number"], request_id=str(uuid4()),
                review_token=row["review_token"], action=verb, body=body)


def receipt(client, url, headers, values):
    return client.get(url+"/receipt", headers=headers, params={
        "number": values["ticket_number"], "request_id": values["request_id"]})


def delta(before, after, recorded):
    assert before.keys() == after.keys()
    for table in before.keys() - set(MUTABLE.values()):
        assert before[table] == after[table], table
    for name in ("support_ticket_messages", "audit"):
        table = MUTABLE[name]
        assert len(after[table]) == len(before[table]) + 1
        assert set(before[table]).issubset(after[table])
    message, = map(json.loads, set(after[MUTABLE["support_ticket_messages"]]) -
                   set(before[MUTABLE["support_ticket_messages"]]))
    event, = map(json.loads, set(after[MUTABLE["audit"]]) - set(before[MUTABLE["audit"]]))
    assert (message["id"], message["ticket_id"], message["author_user_id"], message["author_role"],
            message["body"], message["is_internal"]) == (
        recorded["message_id"], recorded["ticket_id"], recorded["actor_id"],
        recorded["role"], recorded["body"], False)
    assert datetime.fromisoformat(message["created_at"]) == datetime.fromisoformat(recorded["created_at"])
    assert (event["id"], event["tenant_id"], event["actor_user_id"], event["action"],
            event["resource_type"], event["resource_id"]) == (
        recorded["audit_id"], recorded["tenant_id"], recorded["actor_id"],
        f"support.ticket.conversation.{recorded['action']}.v1", "support_ticket", recorded["ticket_id"])
    table = MUTABLE["support_tickets"]
    left = {row["id"]: row for row in map(json.loads, before[table])}
    right = {row["id"]: row for row in map(json.loads, after[table])}
    assert left.keys() == right.keys()
    key = recorded["ticket_id"]
    for other in left.keys() - {key}:
        assert left[other] == right[other]
    original, current = left[key], right[key]
    assert {k:v for k,v in original.items() if k not in {"status","updated_at","closed_at"}} == {
        k:v for k,v in current.items() if k not in {"status","updated_at","closed_at"}}
    assert current["status"] == recorded["result_status"]
    assert datetime.fromisoformat(current["updated_at"]) == datetime.fromisoformat(recorded["created_at"])
    if recorded["result_status"] == "resolved":
        assert current["closed_at"] == current["updated_at"]
    else:
        assert current["closed_at"] is None


def run(secured, *, browser=False, client_factory=TestClient):
    assert not (secured and browser)
    with disposable() as (fresh, pg):
        engines = [fresh(PREFIX+name) for name in NAMES]
        source, restored, auth, cross, partial = engines
        try:
            m.initialize(source)
            initialize(auth, PRODUCT)
            initialize(cross, "hardware")
            org, foreign = uuid4(), uuid4()
            tenants = (org, foreign)
            with sessionmaker(source).begin() as db:
                db.add_all(m.Account(tenant_id=t) for t in tenants)
            seed = security = None
            if secured:
                import pyotp
                controls(auth, PRODUCT)
                seed = pyotp.random_base32()
                security = ProductSecurity(PRODUCT, auth, secret=lambda *_: seed)
            login = configured_fixture_login(PRODUCT, auth, security=security)
            other_login = ProductLogin("hardware", cross)
            actors = {}
            for name, tenant, permissions in (
                ("requester", org, ["customer.read"]),
                ("assigned", org, ["customer.read", "platform.owner"]),
                ("peer", org, ["customer.read"]),
                ("unassigned", org, ["customer.read","platform.owner"]),
                ("owner_only", org, ["platform.owner"]),
                ("foreign", foreign, ["customer.read"]),
            ):
                subject, password = uuid4(), token_urlsafe(24)
                login.provision(str(tenant), str(subject), name, permissions, password=password)
                if secured:
                    security.enroll(str(tenant), str(subject), "fixture")
                actors[name] = (tenant, subject, password)
            cross_password = token_urlsafe(24)
            other_login.provision(str(org), str(uuid4()), "cross", ["hardware.read"], password=cross_password)
            cross_token = other_login.local(str(org), "cross", cross_password)["token"]
            cross_headers = {"Authorization":"Bearer "+cross_token}

            def signin(client, name):
                tenant, actor, password = actors[name]
                result = fixture_login(client, ROOT+"/auth/login",
                    dict(tenant=str(tenant), username=name, password=password), seed=seed)
                token = result.json()["token"]
                current = login.resolve(token)
                assert (current.tenant, current.subject) == (str(tenant), str(actor))
                return {"Authorization":"Bearer "+token}

            url = path(org)
            with client_factory(app(source, login, tenants, staff=(org, actors["assigned"][1]))) as client:
                headers = {name: signin(client, name) for name in actors}
                requester, assigned = headers["requester"], headers["assigned"]
                created = verified(client.post(request_path(org), headers=requester, json=payload()))
                other = verified(client.post(request_path(foreign), headers=headers["foreign"], json=payload()))
                number, key = created["ticket_number"], created["ticket_id"]
                claim = f"{ROOT}/tenants/{org}/ticket-assignment"
                reviewed = verified(client.get(claim, headers=assigned, params={"number":number}))
                assert verified(client.post(claim, headers=assigned, json=reviewed))["assigned"]
                notes = f"{ROOT}/tenants/{org}/tickets/{key}/notes"
                assert client.post(notes, headers=assigned, json={"body":"INTERNAL-FIXTURE-ONLY"}).status_code == 201
                # Representative history with distinct timestamps; real reviewed
                # reply below and all subsequent writes use the public API.
                with sessionmaker(source).begin() as db:
                    for i in range(52):
                        db.add(m.SupportTicketMessage(ticket_id=UUID(key),
                            author_user_id=actors["requester"][1], author_role="customer",
                            body=f"Historical synthetic discussion {i:02d}", is_internal=False,
                            created_at=datetime.now(timezone.utc)-timedelta(days=1, seconds=52-i)))
                initial = review(client, url, requester, number)
                assert initial["role"] == "customer" and initial["message_count"] == 52
                assert len(initial["messages"]) == 50 and initial["next_offset"] == 50
                tail = review(client, url, requester, number, offset=50)
                assert tail["review_token"] == initial["review_token"] and tail["next_offset"] is None
                assert [x["body"] for x in tail["messages"]] == [
                    "Historical synthetic discussion 01","Historical synthetic discussion 00"]
                assert "INTERNAL-FIXTURE-ONLY" not in json.dumps(initial)
                # Existing public reply contract remains compatible and
                # invalidates an earlier new-flow review, even though it did
                # not use the new reviewed audit identity.
                legacy_path = f"{ROOT}/tenants/{org}/tickets/{key}/messages"
                legacy = client.post(legacy_path, headers=requester, json={"body":"Legacy synthetic public reply"})
                assert legacy.status_code == 201 and set(legacy.json()) == {"id","created_at"}
                legacy_state = snapshot(source)
                assert client.post(url,headers=requester,json=action(initial,"reply","Stale after legacy reply")).status_code == 409
                assert snapshot(source) == legacy_state
                current = review(client,url,requester,number)
                assert current["message_count"] == 53 and current["review_token"] != initial["review_token"]
                assert current["messages"][0]["body"] == "Legacy synthetic public reply"
                first = action(current, "reply", "Original exact synthetic customer reply")
                old = verified(client.post(url, headers=requester, json=first))
                assert old["result_status"] == "open"
            before = snapshot(source)
            pg("pg_dump", "-Fc", "--schema="+PRODUCT, "-f", "discussion.dump", PREFIX+"source")
            pg("pg_restore", "-e", "-1", "-d", PREFIX+"restore", "discussion.dump")
            assert snapshot(restored) == before
            pg("pg_dump", "-Fc", "--schema="+PRODUCT, "--exclude-table-data="+PRODUCT+".audit",
               "-f", "discussion-missing-audit.dump", PREFIX+"source")
            pg("pg_restore", "-e", "-1", "-d", PREFIX+"partial", "discussion-missing-audit.dump")
            incomplete = snapshot(partial)
            assert incomplete.keys() == before.keys()
            assert all(incomplete[k] == ([] if k == MUTABLE["audit"] else before[k]) for k in before)
            with client_factory(app(partial,login,tenants)) as client:
                assert receipt(client,url,requester,first).status_code == 409
                assert client.post(url,headers=requester,json=first).status_code == 409
                assert client.get(url,headers=requester,params={"number":number}).status_code == 409
                assert client.post(url,headers=requester,json=dict(first,request_id=str(uuid4()))).status_code == 409
            assert snapshot(partial) == incomplete

            with restricted(restored) as runtime:
                if browser:
                    from .customer_conversation_browser import exercise_browser
                    with _loopback(app(runtime,login,tenants,browser=True)) as origin:
                        result = exercise_browser(origin,org,actors["requester"][2],login,number,expected_status="open")
                    delta(before,snapshot(restored),result)
                    with client_factory(app(runtime,login,tenants)) as cleanup:
                        for h in headers.values():
                            assert cleanup.post(ROOT+"/auth/logout",headers=h).status_code == 200
                    assert snapshot(source) == before
                    assert snapshot(partial) == incomplete
                    other_login.logout(cross_token)
                    assert other_login.resolve(cross_token) is None
                    print("Compiled Customer Operations conversation: exact accessible review, one committed 503, fresh read-only receipt, sign-out and whole-store restored reconciliation passed",flush=True)
                    return
                def make():
                    return client_factory(app(runtime,login,tenants),raise_server_exceptions=False)
                with make() as client:
                    assert verified(receipt(client,url,requester,first)) == old
                    assert verified(client.post(url,headers=requester,json=first)) == old
                    latest = review(client,url,assigned,number)
                    assert latest["role"] == "platform" and latest["allowed_actions"] == ["reply","resolve"]
                    assert latest["message_count"] == 54 and latest["messages"][0]["body"] == first["body"]
                    assert "INTERNAL-FIXTURE-ONLY" not in json.dumps(latest)
                    for name, status in (("peer",404),("unassigned",404),("owner_only",403),("foreign",403)):
                        assert client.get(url,headers=headers[name],params={"number":number}).status_code == status
                        assert client.post(url,headers=headers[name],json=action(latest,"reply","Denied")).status_code == status
                    assert client.get(url,headers=cross_headers,params={"number":number}).status_code in (401,403)
                    assert client.get(path(foreign),headers=headers["foreign"],params={"number":number}).status_code == 404
                    assert review(client,path(foreign),headers["foreign"],other["ticket_number"])["message_count"] == 0
                    assert receipt(client,url,assigned,first).status_code == 404
                    assert review(client,url,assigned,number,offset=2147483647)["messages"] == []
                    for invalid in ({"body":"   "},{"body":"x"*20001},
                                    {"request_id":str(uuid4()).replace("-", "")[:2]},
                                    {"review_token":"not-a-review"},{"action":"delete"},
                                    {"tenant_id":str(foreign)}):
                        assert client.post(url,headers=assigned,json=dict(action(latest,"reply","Invalid request"),**invalid)).status_code == 422
                    assert receipt(client,url,headers["peer"],first).status_code == 404
                    with client_factory(app(runtime,login,tenants,licensed=False)) as denied:
                        assert denied.get(url,headers=requester,params={"number":number}).status_code == 403
                    with client_factory(app(runtime,login,tenants,staff_licensed=False)) as denied:
                        assert denied.get(url,headers=assigned,params={"number":number}).status_code == 404
                        assert verified(denied.get(url,headers=requester,params={"number":number}))["role"] == "customer"
                    assert client.post(url,headers=requester,json=action(review(client,url,requester,number),
                        "resolve","Requester cannot resolve")).status_code == 409
                    assert snapshot(restored) == before
                    broken = action(latest,"reply","Audit rollback synthetic message")
                    msgid = message_identity(UUID(key),org,actors["assigned"][1],UUID(broken["request_id"]))
                    auditid = audit_identity(msgid,"platform","reply",broken["body"])
                    with restored.begin() as db:
                        db.exec_driver_sql(f"ALTER TABLE {PRODUCT}.audit ADD CONSTRAINT synthetic_conversation_abort CHECK (id <> '{auditid}') NOT VALID")
                    assert client.post(url,headers=assigned,json=broken).status_code == 500
                    assert snapshot(restored) == before
                    assert receipt(client,url,assigned,broken).status_code == 404
                    with restored.begin() as db:
                        db.exec_driver_sql(f"ALTER TABLE {PRODUCT}.audit DROP CONSTRAINT synthetic_conversation_abort")
                    assert snapshot(restored) == before

                    same = action(latest,"reply","Assigned support follow-up")
                    barrier = Barrier(2)
                    def submit_same(_):
                        with make() as competing:
                            barrier.wait(timeout=10)
                            return verified(competing.post(url,headers=assigned,json=same))
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        a,b = list(pool.map(submit_same,range(2)))
                    assert a == b
                    assert a["result_status"] == "pending_customer"
                    state = snapshot(restored)
                    delta(before,state,a)
                    assert client.post(url,headers=assigned,json=dict(same,body="Changed body")).status_code == 409
                    assert client.post(url,headers=assigned,json=dict(same,action="resolve")).status_code == 409
                    assert client.post(url,headers=assigned,json=action(latest,"resolve","Stale staff review")).status_code == 409
                    assert snapshot(restored) == state

                    current = review(client,url,requester,number)
                    race = [action(current,"reply",f"Concurrent synthetic reply {i}") for i in range(2)]
                    barrier = Barrier(2)
                    def compete(values):
                        with make() as competing:
                            barrier.wait(timeout=10)
                            response = competing.post(url,headers=requester,json=values)
                            return response.status_code, response.json()
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        results = list(pool.map(compete,race))
                    assert sorted(code for code,_ in results) == [200,409]
                    winning, = [value for code,value in results if code == 200]
                    next_state = snapshot(restored)
                    delta(state,next_state,winning)
                    state = next_state
                    resolve = action(review(client,url,assigned,number),"resolve","Resolved in disposable fixture")
                    assert client.post(url,headers={**assigned,"x-fixture-lost":"yes"},json=resolve).status_code == 503
                # Recover through only reads in a fresh application/connection.
                runtime.dispose()
                with make() as recovered_client:
                    saved = verified(receipt(recovered_client,url,assigned,resolve))
                    assert saved["body"] == resolve["body"] and saved["result_status"] == "resolved"
                    next_state = snapshot(restored)
                    delta(state,next_state,saved)
                    assert snapshot(restored) == next_state
                    state = next_state
                    assert verified(recovered_client.post(url,headers=assigned,json=resolve)) == saved
                    final_review = review(recovered_client,url,requester,number)
                    assert final_review["allowed_actions"] == ["reopen"] and final_review["status"] == "resolved"
                    assert review(recovered_client,url,assigned,number)["allowed_actions"] == []
                    reopened = action(final_review,"reopen","Additional synthetic information")
                    done = verified(recovered_client.post(url,headers=requester,json=reopened))
                    assert done["result_status"] == "open"
                    final = snapshot(restored)
                    delta(state,final,done)
                    assert verified(receipt(recovered_client,url,assigned,resolve)) == saved
                    assert verified(receipt(recovered_client,url,requester,first)) == old
                    assert review(recovered_client,url,requester,number)["closed_at"] is None
                    assert snapshot(restored) == final
                    for h in headers.values():
                        assert recovered_client.post(ROOT+"/auth/logout",headers=h).status_code == 200
                    assert receipt(recovered_client,url,requester,reopened).status_code == 401
                    assert snapshot(restored) == final
            assert snapshot(source) == before
            assert snapshot(partial) == incomplete
            other_login.logout(cross_token)
            assert other_login.resolve(cross_token) is None
            print(f"Customer conversation: Security={secured}, restored restricted runtime, 52-message paging, exact reply/resolve/reopen, rollback, replay, concurrent stale review, fresh read-only receipt, licence/tenant/actor and whole-store reconciliation passed",flush=True)
        finally:
            for engine in engines:
                engine.dispose()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument('--browser', action='store_true')
    args = parser.parse_args()
    for secured in ((False,) if args.browser else (False,True)):
        run(secured,browser=args.browser)
