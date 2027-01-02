"""Reviewed synthetic local maintenance, incident and retirement after restore.

No remote device, agent or telemetry provider is contacted. The restricted
restored product role can change only selected operational state and append
audit rows; all source readings and unrelated assets remain unchanged.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from secrets import token_hex, token_urlsafe
from threading import Barrier, Event
from time import time
from uuid import uuid4

from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from ithute_hardware import create_app, storage as m
from ithute_hardware.service import Binding, Hardware, VerifiedReading
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import initialize
from .reviewed_http_sessions import ReviewedHttpSessions
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .hardware_lifecycle_delta import exact_state

PRODUCT = "hardware"
ROOT = "/api/v1/" + PRODUCT
PREFIX = "hardware_lifecycle"


@contextmanager
def restricted(engine):
    assert engine.url.host == "127.0.0.1" and engine.url.database == PREFIX + "_restore"
    role, secret = "hardware_lifecycle_fixture", token_hex(32)
    with engine.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{secret}'")
        db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {PREFIX}_source, {PREFIX}_auth, {PREFIX}_restore FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE {PREFIX}_restore TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA hardware TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA hardware TO {role}")
        db.exec_driver_sql(f"GRANT INSERT ON hardware.audit TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (tenant_id) ON hardware.accounts TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (maintenance_until, retired) ON hardware.equipment TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (suppressed, acknowledged_by) ON hardware.incidents TO {role}")
    runtime = create_engine(engine.url.set(username=role, password=secret), hide_parameters=True)
    try:
        with runtime.connect() as db:
            assert db.scalar(text("SELECT current_user")) == role
            assert not db.scalar(text("SELECT rolsuper OR rolcreaterole OR rolcreatedb FROM pg_roles WHERE rolname=current_user"))
            assert not db.scalar(text("SELECT has_schema_privilege(current_user,'hardware','CREATE')"))
            for name in (PREFIX+"_source", PREFIX+"_auth"):
                assert not db.scalar(text("SELECT has_database_privilege(current_user,:name,'CONNECT')"), {"name":name})
            for table in ("accounts","equipment","incidents","readings","audit"):
                for op in ("DELETE","TRUNCATE","UPDATE"):
                    assert not db.scalar(text("SELECT has_table_privilege(current_user,:table,:op)"), {"table":"hardware."+table,"op":op})
                assert db.scalar(text("SELECT has_table_privilege(current_user,:table,'INSERT')"), {"table":"hardware."+table}) == (table=="audit")
            for table, columns in (("equipment",("tenant_id","server_id","tag","name","last_seen")),
                                   ("incidents",("equipment_id","opened","resolved","severity","summary"))):
                for col in columns:
                    assert not db.scalar(text("SELECT has_column_privilege(current_user,:table,:col,'UPDATE')"),
                                         {"table":"hardware."+table,"col":col})
        yield runtime
    finally:
        runtime.dispose()


def exercise(secured):
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored, authority = [fresh(PREFIX+"_"+name) for name in ("source","restore","auth")]
        for engine in (source,restored,authority):
            stack.callback(engine.dispose)
        m.initialize(source)
        initialize(authority,PRODUCT)
        tenants = [uuid4(),uuid4()]
        main_node, retire_node, other_node = [uuid4() for _ in range(3)]
        sessions=ReviewedHttpSessions(PRODUCT,authority,secured=secured)
        rights=["platform.owner","hardware.read","hardware.manage","hardware.collect"]
        actors={}
        for name,tenant,permissions in (("operator",tenants[0],rights),("reviewer",tenants[0],rights),
              ("reader",tenants[0],rights[:2]),("unowned",tenants[0],rights[1:]),
              ("foreign",tenants[1],rights)):
            actor,password=uuid4(),token_urlsafe(24)
            sessions.login.provision(str(tenant),str(actor),name,permissions,password=password)
            sessions.enroll(tenant,actor)
            actors[name]=(tenant,actor,password,permissions)
        def acting(origin,name="operator"):
            tenant,actor,password,permissions=actors[name]
            return sessions.acting(origin,tenant,actor,name,password,permissions)
        with source.begin() as db:
            db.execute(m.Account.__table__.insert(),[{"tenant_id":tenant} for tenant in tenants])
        directory={(tenants[0],main_node):"Fixture station",(tenants[0],retire_node):"Retirement station",
                   (tenants[1],other_node):"Foreign station"}
        down=Event()
        calls=[]
        reading=VerifiedReading(tenants[0],main_node,str(main_node),uuid4().hex,int(time())-30,
            {"schema_version":1,"thermal":{"zones_seen":1,"max_celsius":91},"memory":{"total_kb":100,"available_kb":40}})
        def lookup(tenant,node):
            calls.append((tenant,node))
            if down.is_set():
                raise AssertionError("Stored outcome contacted an unavailable fixture directory")
            name=directory.get((tenant,node))
            return Binding(tenant,node,name) if name is not None else None
        def observe(tenant,node):
            assert (tenant,node)==(tenants[0],main_node)
            return reading
        def no_observation(*_):
            raise AssertionError("Unexpected post-restore observation")
        root=lambda t:f"{ROOT}/tenants/{t}"
        base,other=root(tenants[0]),root(tenants[1])
        maintenance=base+"/maintenance-review"
        incident=base+"/incident-review"
        retirement=base+"/retirement"
        lost=[]
        def application(engine,*,source_mode=False,lose=False,expired=False):
            app=create_app(verify=sessions.login,service=Hardware(sessionmaker(engine),lookup,
                observe if source_mode else no_observation))
            ProductLicenses(PRODUCT,{"fixture":{PRODUCT:["view","manage"]}},
                [Subscription(str(t),"fixture","active",0,2 if expired else int(time())+900) for t in tenants],
                required={"hardware.read":"view","hardware.manage":"manage","hardware.collect":"manage"}).install(app)
            if lose:
                @app.middleware("http")
                async def unavailable(request,call_next):
                    response=await call_next(request)
                    if request.method=="POST" and request.url.path in (incident,retirement) and response.status_code==200:
                        lost.append(request.url.path)
                        return JSONResponse({"detail":"Synthetic committed reply unavailable"},503)
                    return response
            return app
        def checked(response,code=200):
            assert response.status_code==code,response.status_code
            return response.json()
        with _loopback(application(source,source_mode=True)) as origin:
            with acting(origin) as client:
                main=checked(client.post(base+"/equipment",json={"server_id":str(main_node),"tag":"STATION"}),201)["id"]
                retiring=checked(client.post(base+"/equipment",json={"server_id":str(retire_node),"tag":"RETIRE"}),201)["id"]
                checked(client.post(base+"/equipment/"+main+"/collect"))
                history=checked(client.get(base+"/equipment/"+main))
                alert,=history["incidents"]
                assert alert["severity"] in ("high","critical") and alert["acknowledged_by"] is None
                alert_id=alert["id"]
            with acting(origin,"foreign") as client:
                checked(client.post(other+"/equipment",json={"server_id":str(other_node),"tag":"STATION"}),201)
        original=snapshot(source)
        pg("pg_dump","-Fc","--schema=hardware","-f","hardware-lifecycle.dump",PREFIX+"_source")
        pg("pg_restore","-e","-1","-d",PREFIX+"_restore","hardware-lifecycle.dump")
        assert snapshot(restored)==original
        runtime=stack.enter_context(restricted(restored))
        active=stack.enter_context(_loopback(application(runtime,lose=True)))
        expired=stack.enter_context(_loopback(application(runtime,expired=True)))
        with acting(expired) as client:
            assert client.get(maintenance,params={"tag":"STATION"}).status_code==403
        with acting(active,"foreign") as client:
            assert client.get(base+"/equipment/"+main).status_code==403
        with acting(active,"unowned") as client:
            assert client.get(maintenance,params={"tag":"STATION"}).status_code==403
        with acting(active) as client:
            original_review=checked(client.get(maintenance,params={"tag":"STATION"}))
            assert original_review["equipment_id"]==main and original_review["previous"] is None
            assert client.get(retirement,params={"tag":"STATION"}).status_code==409
            deadline=int(time())+900
            start={**original_review,"until":deadline}
            with acting(active,"reader") as reader:
                assert reader.post(maintenance,json=start).status_code==403
            with restored.begin() as db:
                db.exec_driver_sql("ALTER TABLE hardware.audit ADD CONSTRAINT fixture_reject_window CHECK (action <> 'maintenance') NOT VALID")
            try:
                # An unhandled database integrity failure returns 500 and
                # Uvicorn closes the connection. Request closure explicitly
                # so the next deliberate operation cannot reuse that socket.
                failed = client.post(maintenance,json=start,headers={"Connection":"close"})
                assert failed.status_code==500
                assert snapshot(restored)==original
            finally:
                with restored.begin() as db:
                    db.exec_driver_sql("ALTER TABLE hardware.audit DROP CONSTRAINT fixture_reject_window")
            assert checked(client.get(maintenance,params={"tag":"STATION"}))==original_review
            result=checked(client.post(maintenance,json=start))
            assert all(result[key]==value for key,value in start.items()) and result["audit_id"]
            assert client.post(maintenance,json=start).status_code==409
            during=checked(client.get(base+"/equipment/"+main))
            assert during["maintenance_until"]==deadline and during["incidents"][0]["suppressed"]
            clear=checked(client.get(maintenance,params={"tag":"STATION"}))
            assert clear["revision"]==original_review["revision"]+1 and clear["previous"]==deadline
            cleared=checked(client.post(maintenance,json={**clear,"until":None}))
            assert cleared["until"] is None and cleared["audit_id"]!=result["audit_id"]
            assert client.post(maintenance,json=start).status_code==409
            reviewed=checked(client.get(incident,params={"tag":"STATION"}))
            assert reviewed["incident_id"]==alert_id and reviewed["maintenance_until"] is None
        barrier=Barrier(2)
        def compete(name):
            with acting(active,name) as client:
                candidate=checked(client.get(incident,params={"tag":"STATION"}))
                assert candidate==reviewed
                barrier.wait(timeout=10)
                return name,client.post(incident,json=candidate).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(compete,("operator","reviewer")))
        (winner,)= [name for name,code in outcomes if code==503]
        assert sorted(code for _,code in outcomes)==[409,503] and lost==[incident]
        incident_status=base+"/equipment/"+main+"/incidents/"+alert_id+"/status"
        with acting(active,"reviewer") as client:
            state=client.get(incident_status)
            assert state.status_code==200 and "no-store" in state.headers["cache-control"]
            assert state.json()=={k:reviewed[k] for k in ("tenant_id","equipment_id","tag","server_id","opened","severity","incident_id")} | {
                "status":"acknowledged","revision":reviewed["revision"]+1,"resolved":None}
            assert client.post(incident,json=reviewed).status_code==409
            retire=checked(client.get(retirement,params={"tag":"RETIRE"}))
            assert retire["equipment_id"]==retiring
            assert client.post(retirement,json=retire).status_code==503 and lost==[incident,retirement]
        down.set()
        count=len(calls)
        committed=snapshot(restored)
        receipt=base+"/equipment/"+retiring+"/retirement/status"
        with acting(active,"reader") as client:
            response=client.get(receipt)
            assert response.status_code==200 and "no-store" in response.headers["cache-control"]
            value=response.json()
            assert value=={**retire,"revision":retire["revision"]+1,"retired":True,"audit_id":value["audit_id"]}
            assert value["audit_id"]
            assert checked(client.get(incident_status))==state.json()
            assert client.post(retirement,json=retire).status_code==403
        with acting(active,"reviewer") as client:
            assert client.post(retirement,json=retire).status_code==409
            assert client.post(incident,json=reviewed).status_code==409
        with acting(active,"foreign") as client:
            assert client.get(receipt).status_code==403
            assert client.get(incident_status).status_code==403
        assert snapshot(restored)==committed and snapshot(source)==original and len(calls)==count
        events=exact_state(original,committed,main,retiring,alert_id,
            str(actors[winner][1]),str(actors["operator"][1]),str(actors["reviewer"][1]))
        assert [e["id"] for e in events if e["action"]=="retire"]==[value["audit_id"]]
        assert {e["id"] for e in events if e["action"]=="maintenance"}=={result["audit_id"],cleared["audit_id"]}
        print(f"Hardware restricted maintenance, one-winner acknowledgement and retirement receipt, Security={secured}; source and readings unchanged")
