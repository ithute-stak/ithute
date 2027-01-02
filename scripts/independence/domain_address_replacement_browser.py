"""Actual restored Domains A-draft replacement; no public DNS or provider calls."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from pathlib import Path
from secrets import token_hex, token_urlsafe
from threading import Barrier
from time import time
from uuid import uuid4

from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from httpx import Client
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from ithute_domains import create_app, storage as m
from ithute_domains.address_replacement import ACTION
from ithute_domains.service import Domains, Package
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize
from .browser_controls import (
    enter_field, reply, require_visible_review, run_local, sign_in, sign_out,
    track_compiled_fonts, verify_compiled_fonts,
)
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .reviewed_http_sessions import ReviewedHttpSessions

ROOT = "/api/v1/domains"
BUILD = Path(__file__).resolve().parents[2] / "products/domains/frontend/build/web"
PREFIX = "address_replacement_fixture"
ZONE = "reviewed.invalid"
HOST = "www." + ZONE
OLD = ["192.0.2.4", "192.0.2.5"]
NEW = ["192.0.2.7", "192.0.2.8"]


@contextmanager
def restricted(engine, password, *, provision=False):
    assert engine.url.host == "127.0.0.1"
    assert engine.url.database in (PREFIX+"_target", PREFIX+"_copy")
    role = "address_replacement_runtime"
    if provision:
        with engine.begin() as db:
            db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{password}'")
            db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {PREFIX}_source,{PREFIX}_auth,{PREFIX}_cross,{PREFIX}_target,{PREFIX}_copy FROM PUBLIC")
            db.exec_driver_sql(f"GRANT CONNECT ON DATABASE {PREFIX}_target,{PREFIX}_copy TO {role}")
            db.exec_driver_sql(f"GRANT USAGE ON SCHEMA domains TO {role}")
            db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA domains TO {role}")
            db.exec_driver_sql(f"GRANT INSERT ON domains.audit TO {role}")
            db.exec_driver_sql(f"GRANT UPDATE (tenant_id) ON domains.accounts TO {role}")
            db.exec_driver_sql(f"GRANT UPDATE (zone_revision,updated_at) ON domains.domains TO {role}")
            db.exec_driver_sql(f"GRANT UPDATE (contents,ttl) ON domains.draft_records TO {role}")
    runtime = create_engine(engine.url.set(username=role, password=password), hide_parameters=True)
    try:
        with runtime.begin() as db:
            assert db.scalar(text("SELECT current_user")) == role
            assert not db.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user"))
            assert not db.scalar(text("SELECT has_schema_privilege(current_user,'domains','CREATE')"))
            for name in ("source", "auth", "cross"):
                assert not db.scalar(text("SELECT has_database_privilege(current_user,:db,'CONNECT')"),
                                     {"db": PREFIX+"_"+name})
            for table in ("domains.audit", "domains.draft_records"):
                for privilege in ("DELETE", "TRUNCATE"):
                    assert not db.scalar(text("SELECT has_table_privilege(current_user,:table,:privilege)"),
                                         {"table": table, "privilege": privilege})
            assert not db.scalar(text("SELECT has_table_privilege(current_user,'domains.audit','UPDATE')"))
            assert not db.scalar(text("SELECT has_table_privilege(current_user,'domains.draft_records','INSERT')"))
            for statement in ("UPDATE domains.audit SET details=details WHERE false",
                              "DELETE FROM domains.audit WHERE false"):
                try:
                    with db.begin_nested():
                        db.exec_driver_sql(statement)
                except DBAPIError as exc:
                    assert exc.orig.sqlstate == "42501"
                else:
                    raise AssertionError("History mutation unexpectedly permitted")
        yield runtime
    finally:
        runtime.dispose()


def rows(snap, table):
    return [json.loads(value) for value in snap["domains", table]]


def one_delta(before, after, receipt):
    """Check every table and every unaffected row, not merely a count."""
    review = receipt["review"]
    assert set(before) == set(after)
    for key in before:
        if key not in {("domains", "domains"), ("domains", "draft_records"), ("domains", "audit")}:
            assert before[key] == after[key], key
    prior = {x["id"]: x for x in rows(before, "domains")}
    current = {x["id"]: x for x in rows(after, "domains")}
    assert prior.keys() == current.keys()
    identifier = review["domain_id"]
    assert prior[identifier]["zone_revision"] == review["revision"]
    for key, original in prior.items():
        if key == identifier:
            assert current[key] == {**original, "zone_revision": receipt["revision"],
                                    "updated_at": current[key]["updated_at"]}
        else:
            assert current[key] == original
    record_key = lambda x: (x["domain_id"], x["name"], x["rtype"])
    prior = {record_key(x): x for x in rows(before, "draft_records")}
    current = {record_key(x): x for x in rows(after, "draft_records")}
    assert prior.keys() == current.keys()
    selected = (identifier, review["name"], "A")
    assert prior[selected]["contents"] == review["previous"] and prior[selected]["ttl"] == review["ttl"]
    for key, original in prior.items():
        assert current[key] == ({**original, "contents": receipt["addresses"]} if key == selected else original)
    events = {x["id"]: x for x in rows(before, "audit")}
    later = {x["id"]: x for x in rows(after, "audit")}
    assert later.keys() == events.keys() | {review["request_id"]}
    assert all(later[key] == original for key, original in events.items())
    event = later[review["request_id"]]
    assert event == dict(id=review["request_id"], tenant_id=review["tenant_id"],
                         actor=review["actor_id"], resource=identifier, action=ACTION,
                         details=receipt, created_at=event["created_at"])


def run(secured=False, *, browser=False):
    if browser and secured:
        raise ValueError("Compiled browser uses local login; actual HTTP covers explicit MFA separately")
    with disposable() as (fresh, pg):
        engines = [fresh(PREFIX+"_"+key) for key in ("source", "target", "copy", "auth", "cross")]
        try:
            exercise(*engines, pg, secured=secured, browser=browser)
        finally:
            for engine in engines:
                engine.dispose()


def exercise(source, target, copy, auth, cross_auth, pg, *, secured, browser):
    tenant, other = uuid4(), uuid4()
    m.initialize(source)
    initialize(auth, "domains")
    authority = ReviewedHttpSessions("domains", auth, secured=secured)
    login = authority.login
    identities = {
        label: (org, uuid4(), token_urlsafe(24), rights)
        for label, org, rights in (
            ("operator", tenant, ["dns.read","dns.manage"]),
            ("peer", tenant, ["dns.read","dns.manage"]),
            ("reader", tenant, ["dns.read"]),
            ("manager", tenant, ["dns.manage"]),
            ("foreign", other, ["dns.read","dns.manage"]),
        )
    }
    for label, (org, actor, password, rights) in identities.items():
        login.provision(str(org), str(actor), label, rights, password=password)
        authority.enroll(org, actor)
    initialize(cross_auth, "hardware")
    cross = ProductLogin("hardware", cross_auth)
    cross_secret = token_urlsafe(24)
    cross.provision(str(tenant), str(identities["operator"][1]), "operator", ["dns.read","dns.manage"], password=cross_secret)
    cross_token = cross.local(str(tenant), "operator", cross_secret)["token"]

    def acting(origin, label):
        org, actor, password, rights = identities[label]
        return authority.acting(origin, org, actor, label, password, rights)

    path = f"{ROOT}/tenants/{tenant}/draft-address-replacement"
    foreign_path = f"{ROOT}/tenants/{other}/draft-address-replacement"
    query = dict(domain=ZONE, name=HOST)
    dns, dns_calls, plans, committed = {}, [], [], []
    outage = False

    def plan(org):
        plans.append(org)
        if outage:
            raise OSError("Synthetic product package unavailable")
        return Package(org, True, 4, 8)

    def txt(name):
        dns_calls.append(name)
        return dns[name]

    def no_tls(*args):
        raise AssertionError("No provider action for local draft replacement")

    def app(engine, *, lose=False, expired=False):
        instance = create_app(verify=login, service=Domains(sessionmaker(engine), plan, txt,
            "mail.example.invalid", certificate=no_tls))
        ProductLicenses("domains", {"fixture": {"domains": ["edit"]}},
            [Subscription(str(org), "fixture", "active", 0, 1 if expired else int(time())+1800)
             for org in (tenant,other)],
            required={"dns.read":"edit","dns.manage":"edit"}).install(instance)
        if lose:
            @instance.middleware("http")
            async def unavailable(request, call_next):
                nonlocal outage
                response = await call_next(request)
                if request.method == "POST" and request.url.path == path and response.status_code == 200:
                    committed.append(response.status_code)
                    outage = True
                    return JSONResponse({"detail":"Synthetic committed response unavailable"},503)
                return response
        return instance

    with source.begin() as db:
        db.execute(m.Account.__table__.insert(), [{"tenant_id": org} for org in (tenant, other)])
    keys = {}
    with _loopback(app(source)) as origin:
        for label, zone in (("operator",ZONE),("foreign","foreign.invalid")):
            org = identities[label][0]
            scope = f"{ROOT}/tenants/{org}"
            with acting(origin,label) as client:
                claim = client.post(scope+"/claims",json={"name":zone})
                assert claim.status_code == 201
                data = claim.json()
                dns[data["verification_record_name"]] = [data["verification_value"]]
                route = scope+"/claims/"+data["id"]
                assert client.post(route+"/verify").json() == {"verified":True}
                keys[label] = data["id"]
                for revision, host in enumerate(("www."+zone,"untouched."+zone)):
                    record = dict(domain=zone,name=host,domain_id=data["id"],revision=revision,
                                  ttl=600,addresses=OLD)
                    response = client.post(scope+"/draft-address",json=record)
                    assert response.status_code == 200, response.status_code
    dns.clear()
    dns_before = len(dns_calls)
    original = snapshot(source)
    pg("pg_dump","-Fc","--schema=domains","-f","replacement-source.dump",PREFIX+"_source")
    pg("pg_restore","-e","-1","-d",PREFIX+"_target","replacement-source.dump")
    assert snapshot(target) == original
    secret = token_hex(32)

    def prepare(client, params=query, target_path=path):
        response = client.get(target_path,params=params)
        assert response.status_code == 200, response.status_code
        return response.json()

    def receipt(client, review, target_path=path):
        return client.get(target_path+"/receipt",params={"request_id":review["request_id"]})

    with restricted(target,secret,provision=True) as runtime:
        with _loopback(app(runtime,expired=True)) as origin, acting(origin,"operator") as client:
            assert client.get(path,params=query).status_code == 403
        with _loopback(app(runtime)) as origin:
            with Client(base_url=origin,trust_env=False) as unsigned:
                assert unsigned.get(path,params=query).status_code == 401
                assert unsigned.get(path,params=query,headers={"Authorization":"Bearer "+cross_token}).status_code == 401
            with acting(origin,"operator") as client:
                review = prepare(client)
                assert review["domain_id"] == keys["operator"] and review["previous"] == OLD
                assert review["revision"] == 2 and review["ttl"] == 600
                body = dict(review=review,addresses=NEW)
                assert receipt(client,review).status_code == 404
                for wrong, status in (("missing."+ZONE,409),("outside.invalid",422)):
                    assert client.get(path,params=dict(domain=ZONE,name=wrong)).status_code == status
                assert client.post(path,json={**body,"addresses":OLD[::-1]}).status_code == 422
                assert client.post(path,json={**body,"addresses":["192.0.2.7","192.0.2.7"]}).status_code == 422
                assert client.post(path,json={**body,"review":{**review,"actor_id":str(uuid4())}}).status_code == 403
                assert client.post(path,json={**body,"review":{**review,"previous":OLD[::-1]}}).status_code == 409
                assert client.post(path,json={**body,"review":{**review,"revision":1}}).status_code == 409
                outage = True
                assert client.post(path,json=body).status_code == 503
                outage = False
                assert snapshot(target) == original
                with target.begin() as db:
                    db.exec_driver_sql("ALTER TABLE domains.audit ADD CONSTRAINT replacement_reject "
                        f"CHECK (id <> '{review['request_id']}') NOT VALID")
                try:
                    assert client.post(path,json=body).status_code == 409
                    assert receipt(client,review).status_code == 404
                    assert snapshot(target) == original
                finally:
                    with target.begin() as db:
                        db.exec_driver_sql("ALTER TABLE domains.audit DROP CONSTRAINT replacement_reject")
            for label, code in (("reader",403),("manager",403),("foreign",404)):
                with acting(origin,label) as client:
                    target_path = foreign_path if label == "foreign" else path
                    assert client.get(target_path,params=query).status_code == code
                    assert client.post(target_path,json=body).status_code == 403
                    assert receipt(client,review,target_path).status_code == code
            # Both independent actors review the same existing revision before
            # the concurrent writes. Login admission is serialized, not writes.
            with acting(origin,"peer") as client:
                peer = prepare(client)
            gate = Barrier(2,timeout=15)
            def race(args):
                label, draft, values = args
                with acting(origin,label) as client:
                    gate.wait()
                    result = client.post(path,json=dict(review=draft,addresses=values))
                    return label,result.status_code,result.json()
            with ThreadPoolExecutor(max_workers=2) as pool:
                outcomes = list(pool.map(race,(("operator",review,NEW),("peer",peer,["192.0.2.19"]))))
            assert sorted(item[1] for item in outcomes) == [200,409]
            winner_label, _, winner = next(x for x in outcomes if x[1] == 200)
            baseline = snapshot(target)
            one_delta(original,baseline,winner)
            with acting(origin,winner_label) as client:
                assert receipt(client,winner["review"]).json() == winner
            other_label = "peer" if winner_label == "operator" else "operator"
            with acting(origin,other_label) as client:
                assert receipt(client,winner["review"]).status_code == 404
        # Recover a committed response over actual loopback with the package
        # provider intentionally unavailable and an exact historical receipt.
        instance = app(runtime,lose=True)
        if browser:
            verify_compiled_fonts(BUILD)
            instance.mount("/",StaticFiles(directory=BUILD,html=True))
        with _loopback(instance) as origin:
            saved = None
            wanted = ["192.0.2.24","192.0.2.25"]
            if browser:
                def drive(page, origin):
                    nonlocal saved
                    fonts = track_compiled_fonts(page,origin)
                    token = sign_in(page,origin,ROOT,str(tenant),identities["operator"][2],login)
                    button = lambda label: page.get_by_role("button",name=label,exact=True)
                    def enter(label,value):
                        field = page.get_by_role("textbox",name=label,exact=False).first
                        field.scroll_into_view_if_needed()
                        enter_field(page,field,value,obscured=False)
                    enter("Replacement managed zone",ZONE)
                    enter("Replacement full host name",HOST)
                    enter("New IPv4 addresses",",".join(wanted))
                    with reply(page,origin,path+"?domain="+ZONE+"&name="+HOST,"GET") as prepared:
                        button("Review address replacement").click()
                    assert prepared.value.status == 200
                    draft = prepared.value.json()
                    assert draft["previous"] == winner["addresses"] and draft["revision"] == 3
                    assert draft["ttl"] == 600 and draft["name"] == HOST
                    labels = [HOST+" · A · Local draft","Zone · "+ZONE,"Reviewed revision · 3",
                              "Retained lifetime · 600 seconds","Reference · "+draft["request_id"],
                              "Unpublished only · No public DNS change",
                              *["Previous · "+v for v in draft["previous"]],
                              *["Replacement · "+v for v in wanted]]
                    confirm = button("Confirm unpublished address replacement")
                    require_visible_review(page,confirm,["Check address replacement details",*labels])
                    with reply(page,origin,path,"POST") as posted:
                        confirm.click()
                    assert posted.value.status == 503
                    assert posted.value.request.post_data_json == dict(review=draft,addresses=wanted)
                    check = button("Check stored replacement receipt")
                    require_visible_review(page,check,["Reference · "+draft["request_id"],
                        "Outcome unconfirmed. Keep this replacement reference and check the stored receipt. Do not repeat the request."])
                    assert not confirm.count()
                    url = path+"/receipt?request_id="+draft["request_id"]
                    with reply(page,origin,url,"GET") as recovered:
                        check.click()
                    saved = recovered.value.json()
                    assert recovered.value.status == 200
                    assert saved == dict(review=draft,addresses=wanted,revision=4,published=False)
                    # Labels describe the historical values; no second POST.
                    expected = ["Stored address replacement receipt",*labels,"Saved draft revision · 4"]
                    require_visible_review(page,button("Clear replacement receipt"),expected)
                    assert not confirm.count()
                    sign_out(page,origin,ROOT,token,login)
                    token = sign_in(page,origin,ROOT,str(tenant),identities["operator"][2],login)
                    enter("Address replacement reference",draft["request_id"])
                    with reply(page,origin,url,"GET") as historical:
                        button("Find address replacement receipt").click()
                    assert historical.value.status == 200 and historical.value.json() == saved
                    require_visible_review(page,button("Clear replacement receipt"),expected)
                    sign_out(page,origin,ROOT,token,login)
                    fonts()
                run_local(ROOT,(origin,),drive,[200,503,200,200,200])
            else:
                with acting(origin,"operator") as client:
                    draft = prepare(client)
                    assert draft["previous"] == winner["addresses"] and draft["revision"] == 3
                    assert client.post(path,json=dict(review=draft,addresses=wanted)).status_code == 503
                    recovered = receipt(client,draft)
                    assert recovered.status_code == 200
                    saved = recovered.json()
                    assert saved == dict(review=draft,addresses=wanted,revision=4,published=False)
            assert saved and committed == [200] and outage
            after = snapshot(target)
            one_delta(baseline,after,saved)
            count = len(plans)
            with acting(origin,"operator") as client:
                assert receipt(client,saved["review"]).json() == saved
                assert client.post(path,json=dict(review=saved["review"],addresses=wanted)).status_code == 409
            with acting(origin,"peer") as client:
                assert receipt(client,saved["review"]).status_code == 404
            assert len(plans) == count and len(dns_calls) == dns_before
            assert snapshot(target) == after
        # A later legitimate legacy TTL change is deliberately different from
        # the reviewed replacement. Its receipt must still describe old TTL
        # and addresses, not silently become the current record.
        outage = False
        with _loopback(app(runtime)) as origin, acting(origin,"operator") as client:
            ttl_path = f"{ROOT}/tenants/{tenant}/draft-ttl"
            ttl = dict(domain_id=keys["operator"],domain=ZONE,name=HOST,type="A",
                       revision=4,previous=600,ttl=900)
            assert client.post(ttl_path,json=ttl).status_code == 200
            assert receipt(client,saved["review"]).json() == saved
            current = client.get(f"{ROOT}/tenants/{tenant}/draft-address",params=query).json()
            assert current["ttl"] == 900 and current["revision"] == 5 and current["addresses"] == wanted
        final = snapshot(target)
        # Exact additional legacy TTL delta: all tables and other records kept.
        for table in set(final) - {("domains","audit"),("domains","domains"),("domains","draft_records")}:
            assert final[table] == after[table]
        previous_events = {x["id"]:x for x in rows(after,"audit")}
        current_events = {x["id"]:x for x in rows(final,"audit")}
        assert len(current_events) == len(previous_events)+1
        assert all(current_events[k] == v for k,v in previous_events.items())
        new_event, = set(current_events)-set(previous_events)
        assert current_events[new_event]["details"] == dict(name=HOST,type="A",previous=600,ttl=900,revision=5)
        a,b = ({x["id"]:x for x in rows(values,"domains")} for values in (after,final))
        assert a.keys() == b.keys()
        assert all(b[k] == ({**v,"zone_revision":5,"updated_at":b[k]["updated_at"]} if k==keys["operator"] else v)
                   for k,v in a.items())
        record_key = lambda x: (x["domain_id"],x["name"],x["rtype"])
        a,b = ({record_key(x):x for x in rows(values,"draft_records")} for values in (after,final))
        assert a.keys() == b.keys()
        assert all(b[k] == ({**v,"ttl":900} if k==(keys["operator"],HOST,"A") else v) for k,v in a.items())
    # Transfer the verified state to a second disposable DB. Reapply the
    # explicit least-privilege grants (schema-only backup excludes database ACL).
    assert snapshot(source) == original
    pg("pg_dump","-Fc","--schema=domains","-f","replacement-final.dump",PREFIX+"_target")
    pg("pg_restore","-e","-1","-d",PREFIX+"_copy","replacement-final.dump")
    assert snapshot(copy) == final
    # pg_dump includes table/column ACLs and role still exists in this cluster.
    outage = True
    count = len(plans)
    with restricted(copy,secret) as runtime, _loopback(app(runtime)) as origin:
        with acting(origin,"operator") as client:
            assert receipt(client,saved["review"]).json() == saved
        with acting(origin,"peer") as client:
            assert receipt(client,saved["review"]).status_code == 404
        with acting(origin,"foreign") as client:
            assert receipt(client,saved["review"],foreign_path).status_code == 404
    assert len(plans)==count and len(dns_calls)==dns_before
    assert snapshot(source)==original and snapshot(target)==final==snapshot(copy)
    cross.logout(cross_token)
    assert cross.resolve(cross_token) is None
    print("Domains reviewed A draft replacement: restricted restore, exact historical receipt, rollback, concurrency, no public DNS",
          "Security MFA" if secured else "local sign-in", "compiled" if browser else "real HTTP")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--http-only",action="store_true")
    args = parser.parse_args()
    run(True,browser=False)
    run(False,browser=not args.http_only)
