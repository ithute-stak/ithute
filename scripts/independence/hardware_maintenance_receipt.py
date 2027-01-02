"""Disposable, actual HTTP and compiled-browser maintenance receipt rehearsal."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path
from secrets import token_hex, token_urlsafe
from threading import Barrier, Event
from time import time
from uuid import uuid4

from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from httpx import Client
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from ithute_hardware import create_app, storage as m
from ithute_hardware.migrations import (prepare_receipt_reference as prepare_reference,
                                        stage_receipts as stage, RECEIPT_SCHEMA as SCHEMA)
from ithute_hardware.migrations import PLAN
from ithute_hardware.service import Binding, Hardware
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import initialize
from ithute_shared.schema_migrations import MigrationConflict
from .browser_controls import (enter_field, reply, require_visible_review,
                               run_local, sign_in, sign_out)
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .reviewed_http_sessions import ReviewedHttpSessions
from .reviewed_workload import additions, unchanged_except

ROOT = "/api/v1/hardware"
BUILD = Path(__file__).resolve().parents[2] / "products/hardware/frontend/build/web"
PREFIX = "hw_receipt_fixture"


@contextmanager
def scoped_runtime(engine, *, restored_copy=False, secret=None):
    assert engine.url.host == "127.0.0.1"
    assert engine.url.database == PREFIX + ("_copy" if restored_copy else "_target")
    role = "hw_receipt_fixture_runtime"
    if not restored_copy:
        assert secret
        with engine.begin() as db:
            db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{secret}'")
            db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {PREFIX}_source,{PREFIX}_auth,{PREFIX}_reference,{PREFIX}_target,{PREFIX}_copy,{PREFIX}_v2 FROM PUBLIC")
            db.exec_driver_sql(f"GRANT CONNECT ON DATABASE {PREFIX}_target,{PREFIX}_copy TO {role}")
            db.exec_driver_sql(f"GRANT USAGE ON SCHEMA hardware,{SCHEMA} TO {role}")
            db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA hardware,{SCHEMA} TO {role}")
            db.exec_driver_sql(f"GRANT INSERT ON hardware.audit,{SCHEMA}.maintenance TO {role}")
            db.exec_driver_sql(f"GRANT UPDATE (tenant_id) ON hardware.accounts TO {role}")
            db.exec_driver_sql(f"GRANT UPDATE (maintenance_until) ON hardware.equipment TO {role}")
            db.exec_driver_sql(f"GRANT UPDATE (suppressed) ON hardware.incidents TO {role}")
    runtime = create_engine(engine.url.set(username=role, password=secret), hide_parameters=True)
    try:
        with runtime.begin() as db:
            assert db.scalar(text("SELECT current_user")) == role
            for schema in ("hardware", SCHEMA):
                assert not db.scalar(text("SELECT has_schema_privilege(current_user,:schema,'CREATE')"), {"schema": schema})
            for name in ("source", "auth", "reference", "v2"):
                assert not db.scalar(text("SELECT has_database_privilege(current_user,:name,'CONNECT')"),
                                     {"name": PREFIX+"_"+name})
            for table in ("hardware.audit", SCHEMA+".maintenance"):
                for privilege in ("UPDATE", "DELETE", "TRUNCATE"):
                    assert not db.scalar(text("SELECT has_table_privilege(current_user,:table,:privilege)"),
                                         {"table":table,"privilege":privilege})
                for operation in (f"UPDATE {table} SET audit_id=audit_id WHERE false"
                                  if table.startswith(SCHEMA) else
                                  f"UPDATE {table} SET actor=actor WHERE false",
                                  f"DELETE FROM {table} WHERE false"):
                    try:
                        with db.begin_nested():
                            db.exec_driver_sql(operation)
                    except DBAPIError as exc:
                        assert exc.orig.sqlstate == "42501"
                    else:
                        raise AssertionError("Unexpected history mutation")
        yield runtime
    finally:
        runtime.dispose()


def browser_flow(page, origin, tenant, password, login, expected, history, down):
    # Use actual accessible controls and real response data, no DOM injection.
    page.set_viewport_size({"width": 480, "height": 760})
    path = f"{ROOT}/tenants/{tenant}/maintenance-review"
    token = sign_in(page, origin, ROOT, tenant, password, login)
    page.get_by_role("button", name="Check equipment", exact=True).wait_for()
    fields = page.locator("flt-semantics input, flt-semantics textarea")
    enter_field(page, fields.first, "LAB", obscured=False)
    def press(label):
        page.get_by_role("button", name=label, exact=True).click()
    with reply(page, origin, path+"?tag=LAB", "GET") as reviewed:
        press("Check equipment")
    assert reviewed.value.status == 200 and reviewed.value.json() == {k:v for k,v in expected.items() if k!="until"}
    press("Clear window")
    stamp = datetime.fromtimestamp(expected["previous"], tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    require_visible_review(page, page.get_by_role("button", name="Confirm change", exact=True), [
        "End maintenance now?", "Recorded deadline · "+stamp+" UTC",
        "Equipment revision · "+str(expected["revision"])])
    with reply(page, origin, path, "POST") as accepted:
        press("Confirm change")
    assert accepted.value.status == 503
    assert accepted.value.request.post_data_json == expected and down.is_set()
    receipt_path = path+"/receipt?equipment_id="+expected["equipment_id"]+"&revision="+str(expected["revision"])
    with reply(page, origin, receipt_path, "GET") as saved:
        press("Check maintenance receipt")
    assert saved.value.status == 200
    assert saved.value.json() == history()
    audit = saved.value.json()["audit_id"]
    require_visible_review(page, page.get_by_role("button", name="Check equipment", exact=True), [
        "Maintenance receipt recovered for LAB. This is a historical result, not current equipment state.",
        "Previous deadline · "+stamp+" UTC", "Confirmed deadline · cleared",
        "Audit reference · "+audit])
    assert page.get_by_role("button", name="Confirm change", exact=True).count() == 0
    sign_out(page, origin, ROOT, token, login)


def run(secured=False, *, browser=False):
    assert not (browser and secured)
    with disposable() as (fresh, pg), ExitStack() as stack:
        ref, source, target, auth, copy, upgraded = [fresh(PREFIX+"_"+name)
            for name in ("reference","source","target","auth","copy","v2")]
        for engine in (ref,source,target,auth,copy,upgraded):
            stack.callback(engine.dispose)
        approved = prepare_reference(ref)
        m.initialize(source)
        initialize(auth, "hardware")
        tenant, other, asset, foreign_asset, node, other_node, legacy = [uuid4() for _ in range(7)]
        deadline = int(time()) + 1800
        sessions = ReviewedHttpSessions("hardware", auth, secured=secured)
        roles = ["platform.owner", "hardware.read", "hardware.manage"]
        identities={}
        for name,org,permissions in (("operator",tenant,roles),("alternate",tenant,roles),
            ("reader",tenant,roles[:2]),("foreign",other,roles),("unowned",tenant,roles[1:])):
            actor,password=uuid4(),token_urlsafe(24)
            sessions.login.provision(str(org),str(actor),name,permissions,password=password)
            sessions.enroll(org,actor)
            identities[name]=(org,actor,password,permissions)
        def acting(origin,name="operator"):
            org,actor,password,permissions=identities[name]
            return sessions.acting(origin,org,actor,name,password,permissions)
        with source.begin() as db:
            db.execute(m.Account.__table__.insert(),[{"tenant_id":t} for t in (tenant,other)])
            db.execute(m.Equipment.__table__.insert(), [
                dict(id=asset,tenant_id=tenant,server_id=node,tag="LAB",name="Test station",
                     retired=False,maintenance_until=deadline,last_seen=None),
                dict(id=foreign_asset,tenant_id=other,server_id=other_node,tag="LAB",name="Other station",
                     retired=False,maintenance_until=None,last_seen=None)])
            db.execute(m.Audit.__table__.insert(), [
                dict(id=uuid4(),equipment_id=asset,actor=legacy,action="register",reference=asset),
                dict(id=uuid4(),equipment_id=asset,actor=legacy,action="maintenance",reference=asset),
                dict(id=uuid4(),equipment_id=foreign_asset,actor=legacy,action="register",reference=foreign_asset)])
        original=snapshot(source)
        pg("pg_dump","-Fc","--schema=hardware","-f","receipt-source.dump",PREFIX+"_source")
        pg("pg_restore","-e","-1","-d",PREFIX+"_target","receipt-source.dump")
        assert snapshot(target)==original
        pg("pg_restore","-e","-1","-d",PREFIX+"_v2","receipt-source.dump")
        with upgraded.begin() as db:
            PLAN.transition(db, approved.native, 2)
        migrated=snapshot(upgraded)
        assert all(migrated[table]==rows for table,rows in original.items())
        with upgraded.begin() as db:
            assert stage(db,approved)
            assert not stage(db,approved)
        assert snapshot(upgraded)=={**migrated,(SCHEMA,"maintenance"):[]}
        # Wrong independent reference rolls back even if the caller catches the
        # error; a normal caller rollback also leaves the exact V1 store.
        with target.begin() as db:
            try:
                stage(db,replace(approved,shape="0"*64))
            except MigrationConflict:
                pass
            else:
                raise AssertionError("Incorrect receipt reference accepted")
        assert snapshot(target)==original
        with target.connect() as db:
            transaction=db.begin()
            assert stage(db,approved)
            transaction.rollback()
        assert snapshot(target)==original
        def install(_):
            with target.begin() as db:
                return stage(db,approved)
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(install,range(2)))==[False,True]
        empty=snapshot(target)
        assert empty=={**original,(SCHEMA,"maintenance"):[]}
        with target.begin() as db:
            assert stage(db,approved) is False
        with target.connect() as db:
            transaction=db.begin()
            db.exec_driver_sql("ALTER TABLE hardware_receipts_v1.maintenance ADD COLUMN fixture_drift integer")
            try:
                stage(db,approved)
            except MigrationConflict:
                pass
            else:
                raise AssertionError("Unexpected receipt schema drift accepted")
            transaction.rollback()
        assert snapshot(target)==empty
        with target.connect() as db:
            transaction=db.begin()
            db.exec_driver_sql("GRANT SELECT (actor) ON hardware_receipts_v1.maintenance TO PUBLIC")
            try:
                stage(db,approved)
            except MigrationConflict:
                pass
            else:
                raise AssertionError("Unexpected public column grant accepted")
            transaction.rollback()
        assert snapshot(target)==empty
        secret=token_hex(32)
        runtime=stack.enter_context(scoped_runtime(target,secret=secret))
        down=Event()
        calls=[]
        lost=[]
        def directory(org,server):
            calls.append((org,server))
            if down.is_set():
                raise AssertionError("Historical receipt contacted directory")
            assert (org,server) in ((tenant,node),(other,other_node))
            return Binding(org,server,"Test station" if org==tenant else "Other station")
        def no_observation(*_):
            raise AssertionError("Unexpected reading")
        path=f"{ROOT}/tenants/{tenant}/maintenance-review"
        expected=dict(tenant_id=str(tenant),equipment_id=str(asset),server_id=str(node),
                      tag="LAB",name="Test station",revision=2,previous=deadline,until=None)
        query={"equipment_id":str(asset),"revision":2}
        def application(db,*,enabled=True,mask=False,expired=False):
            app=create_app(verify=sessions.login,service=Hardware(sessionmaker(db),directory,no_observation),
                maintenance_receipts=enabled)
            ProductLicenses("hardware",{"fixture":{"hardware":["view","manage"]}},
                [Subscription(str(t),"fixture","active",0,2 if expired else int(time())+900) for t in (tenant,other)],
                required={"hardware.read":"view","hardware.manage":"manage"}).install(app)
            if mask:
                @app.middleware("http")
                async def unavailable(request,call_next):
                    response=await call_next(request)
                    if request.method=="POST" and request.url.path==path and response.status_code==200:
                        lost.append(True)
                        down.set()
                        return JSONResponse({"detail":"Synthetic committed reply unavailable"},503)
                    return response
            if browser and mask:
                app.mount("/",StaticFiles(directory=BUILD,html=True))
            return app
        # Merely constructing the enabled application against an untouched
        # disposable V1 store cannot create the extension or infer history.
        # Absence remains an explicit unavailable response, with no DDL.
        with _loopback(application(source)) as unprepared:
            with acting(unprepared) as client:
                assert client.get(path+"/receipt",params=query).status_code==503
            assert snapshot(source)==original
        origin=stack.enter_context(_loopback(application(runtime,mask=True)))
        normal=stack.enter_context(_loopback(application(runtime)))
        disabled=stack.enter_context(_loopback(application(runtime,enabled=False)))
        expired=stack.enter_context(_loopback(application(runtime,expired=True)))
        with Client(base_url=origin,trust_env=False,timeout=10) as unauthenticated:
            assert unauthenticated.get(path+"/receipt",params=query).status_code==401
        with acting(disabled) as client:
            assert client.get(path+"/receipt",params=query).status_code==404
        with acting(expired) as client:
            assert client.get(path+"/receipt",params=query).status_code==403
        with acting(origin,"foreign") as client:
            assert client.get(path+"/receipt",params=query).status_code==403
        with acting(origin,"unowned") as client:
            assert client.get(path+"/receipt",params=query).status_code==403
        with acting(origin) as client:
            assert client.get(path+"/receipt",params={**query,"revision":1}).status_code==404
            assert client.get(path+"/receipt",params=query).status_code==404
            assert client.get(path,params={"tag":"LAB"}).json()=={k:v for k,v in expected.items() if k!="until"}
            with target.begin() as db:
                db.exec_driver_sql("ALTER TABLE hardware_receipts_v1.maintenance ADD CONSTRAINT fixture_reject_receipt CHECK (tag <> 'LAB') NOT VALID")
            try:
                assert client.post(path,json=expected).status_code==503
                assert snapshot(target)==empty and lost==[]
                assert client.get(path+"/receipt",params=query).status_code==404
            finally:
                with target.begin() as db:
                    db.exec_driver_sql("ALTER TABLE hardware_receipts_v1.maintenance DROP CONSTRAINT fixture_reject_receipt")
        with acting(origin,"reader") as client:
            assert client.post(path,json=expected).status_code==403
        def stored():
            row,=snapshot(target)[SCHEMA,"maintenance"]
            value=json.loads(row)
            return {k:v for k,v in value.items() if k!="actor"}
        if browser:
            run_local(ROOT,(origin,str(tenant),identities["operator"][2],sessions.login,expected,stored,down),
                      browser_flow,[200,503,200])
            winner,loser="operator","alternate"
        else:
            barrier=Barrier(2)
            def compete(name):
                with acting(origin,name) as client:
                    barrier.wait(timeout=10)
                    return name,client.post(path,json=expected).status_code
            with ThreadPoolExecutor(max_workers=2) as pool:
                outcomes=list(pool.map(compete,("operator","alternate")))
            assert sorted(status for _,status in outcomes)==[409,503]
            winner,= [name for name,status in outcomes if status==503]
            loser,= [name for name,status in outcomes if status==409]
        assert lost==[True] and down.is_set()
        first=stored()
        assert first=={**expected,"audit_id":first["audit_id"]}
        count=len(calls)
        with acting(origin,winner) as client:
            response=client.get(path+"/receipt",params=query)
            assert response.status_code==200 and "no-store" in response.headers["cache-control"]
            assert response.json()==first
            assert client.post(path,json=expected).status_code==409
        for name in (loser,"reader"):
            with acting(origin,name) as client:
                assert client.get(path+"/receipt",params=query).status_code==404
        assert len(calls)==count
        committed=snapshot(target)
        unchanged_except(empty,committed,{("hardware","equipment"),("hardware","audit"),(SCHEMA,"maintenance")})
        before={r["id"]:r for r in map(json.loads,empty["hardware","equipment"])}
        before[str(asset)]["maintenance_until"]=None
        assert {r["id"]:r for r in map(json.loads,committed["hardware","equipment"])}==before
        event,=additions(empty,committed,("hardware","audit"),1)
        assert (event["id"],event["actor"],event["reference"],event["action"])==(
            first["audit_id"],str(identities[winner][1]),str(asset),"maintenance")
        assert json.loads(committed[SCHEMA,"maintenance"][0])["actor"]==str(identities[winner][1])
        # A subsequent unrelated legacy change must not rewrite the original
        # receipt; no historical receipt is fabricated for that legacy action.
        down.clear()
        with acting(normal,loser) as client:
            legacy_path=path.removesuffix("/maintenance-review")+"/equipment/"+str(asset)+"/maintenance"
            later=deadline+3600
            response=client.put(legacy_path,json={"until":later})
            assert response.status_code==200 and response.json()=={"until":later}
        down.set()
        after=snapshot(target)
        unchanged_except(committed,after,{("hardware","equipment"),("hardware","audit")})
        assert after[SCHEMA,"maintenance"]==committed[SCHEMA,"maintenance"]
        count=len(calls)
        with acting(origin,winner) as client:
            assert client.get(path+"/receipt",params=query).json()==first
        pg("pg_dump","-Fc","--schema=hardware","--schema="+SCHEMA,"-f","receipt-copy.dump",PREFIX+"_target")
        pg("pg_restore","-e","-1","-d",PREFIX+"_copy","receipt-copy.dump")
        assert snapshot(copy)==after
        with copy.begin() as db:
            assert stage(db,approved) is False
        recovered=stack.enter_context(scoped_runtime(copy,restored_copy=True,secret=secret))
        recovered_origin=stack.enter_context(_loopback(application(recovered)))
        with acting(recovered_origin,winner) as client:
            assert client.get(path+"/receipt",params=query).json()==first
        with acting(recovered_origin,loser) as client:
            assert client.get(path+"/receipt",params=query).status_code==404
        assert len(calls)==count and snapshot(source)==original and snapshot(copy)==after
        print(f"Hardware exact stored maintenance receipt, schema rollback/replay, scope, restore and unchanged source passed; Security={secured}, compiled={browser}")
