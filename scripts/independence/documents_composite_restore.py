"""Complete disposable Business Documents encrypted and ownership recovery.

The document totals worker is a fixed synthetic response or outage. No emails,
payments, providers, remote servers, real records or external custody are used.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from datetime import date
from hashlib import sha256
from hmac import new as hmac_new
import json
from secrets import token_bytes, token_hex, token_urlsafe
from threading import Barrier
from time import time
from unittest.mock import patch
from uuid import UUID, uuid4, uuid5

from cryptography.fernet import Fernet
from fastapi.responses import JSONResponse
from httpx import Client, ConnectError, Request, Response
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from ithute_business_documents import create_app, storage, migrations
from ithute_business_documents.service import BusinessDocuments
from ithute_document_engine import archive, accounting
from ithute_document_engine.documents import Document
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import initialize, ProductLogin

from .composite_fixture_login import CompositeFixtureLogin
from .documents_composite_delta import PRODUCT, NAMES, reconcile
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .workload_archive import rehearse_partial
from .native_schema_cycle import exercise as migrate_versions, runtime_history_denied
from .native_schema_rehearsal import apply, history, permissions as native_schema_permissions, role_before_upgrade
from ithute_shared.schema_migrations import JOURNAL, ident

PREFIX = "documents_archive"
ISSUED = "2026-01-01"
ROOT = "/api/v1/"+PRODUCT


def checked(r, code=200):
    assert r.status_code==code, (r.request.method,r.request.url.path,r.status_code)
    if code==200:
        assert "no-store" in r.headers["cache-control"]
    return r.json()


def headers(token):
    return {"Authorization":"Bearer "+token}


@contextmanager
def restricted(engine, forbidden):
    role, password = "documents_composite_fixture", token_hex(32)
    assert engine.url.database == PREFIX+"_restore" and engine.url.host=="127.0.0.1"
    with engine.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{password}'")
        db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {PREFIX}_restore FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE {PREFIX}_restore TO {role}")
        for grant in (
            f"GRANT USAGE ON SCHEMA {PRODUCT} TO {role}",
            f"GRANT SELECT ON ALL TABLES IN SCHEMA {PRODUCT} TO {role}",
            # PostgreSQL requires a column UPDATE right for a row lock;
            # this role has no directory update API, tenant/subject grant,
            # or authority to insert/delete directory records.
            f"GRANT UPDATE (id) ON {PRODUCT}.mailboxes TO {role}",
            f"GRANT INSERT ON {PRODUCT}.imail_archive, {PRODUCT}.imail_series, {PRODUCT}.imail_activity TO {role}",
            f"GRANT UPDATE (number) ON {PRODUCT}.imail_series TO {role}",
        ):
            db.exec_driver_sql(grant)
    runtime=create_engine(engine.url.set(username=role,password=password),hide_parameters=True)
    try:
        with runtime.connect() as db:
            assert not db.scalar(text("SELECT rolsuper OR rolcreaterole OR rolcreatedb FROM pg_roles WHERE rolname=current_user"))
            assert not db.scalar(text("SELECT has_schema_privilege(current_user,:schema,'CREATE')"),{"schema":PRODUCT})
            for name in forbidden:
                assert not db.scalar(text("SELECT has_database_privilege(current_user,:name,'CONNECT')"),{"name":name})
            for table in NAMES:
                for op in ("UPDATE","DELETE","TRUNCATE"):
                    assert not db.scalar(text("SELECT has_table_privilege(current_user,:t,:op)"),{"t":PRODUCT+"."+table,"op":op})
                if table not in ("imail_archive","imail_series","imail_activity"):
                    assert not db.scalar(text("SELECT has_table_privilege(current_user,:t,'INSERT')"),{"t":PRODUCT+"."+table})
            for col in ("tenant_id","subject","address","status"):
                assert not db.scalar(text("SELECT has_column_privilege(current_user,:t,:c,'UPDATE')"),{"t":PRODUCT+".mailboxes","c":col})
        yield runtime
    finally:
        runtime.dispose()


def make_service(engine,cipher,digest):
    return BusinessDocuments(sessions=sessionmaker(engine),
        encrypt=lambda v:cipher.encrypt(v.encode()).decode(),
        decrypt=lambda v:cipher.decrypt(v.encode()).decode(),
        digest=digest,worker_url="http://unused.invalid")


def make_app(login,service,tenants,*,licensed=True,lost=None):
    app=create_app(verify=login,service=service)
    ProductLicenses(PRODUCT,{"fixture":{PRODUCT:["view"]}},[
        Subscription(str(t),"fixture","active",0,int(time())+1800 if licensed else 1) for t in tenants],
        required={"documents.read":"view","documents.write":"view"}).install(app)
    if lost is not None:
        @app.middleware("http")
        async def unavailable(request,call_next):
            response=await call_next(request)
            if (request.method=="POST" and request.url.path.endswith(("/delivery-notes", "/quotations"))
                and request.headers.get("X-Synthetic-Lost")=="1" and response.status_code==200):
                lost.append(200)
                return JSONResponse({"detail":"Synthetic committed response unavailable"},503)
            return response
    return app


def seed(engine,service,tenants,actors,owners):
    storage.initialize(engine)
    addresses=[f"{actor}@example.invalid" for actor in actors]
    with engine.begin() as db:
        for index,(actor,key) in enumerate(zip(actors,owners)):
            db.execute(storage.Owner.__table__.insert(),dict(id=key,tenant_id=tenants[index//2 if index<4 else 0],
                subject=str(actor),address=addresses[index],status="active" if index<4 else "inactive"))
    rows=[]
    for lane in range(2):
        owner,reviewer=owners[2*lane:2*lane+2]
        with service.sessions() as db:
            customer=archive.DirectoryEntry(category="customer",name=f"Fixture customer {lane}")
            customer_id=service.store.save(db,owner,archive.Save(data=customer))["id"]
            supplier=archive.DirectoryEntry(category="supplier",name=f"Fixture supplier {lane}")
            supplier_id=service.store.save(db,owner,archive.Save(data=supplier))["id"]
            delivery_fields=dict(company=f"Fixture issuer {lane}",party=customer.name,issued=ISSUED,
                                 detail=f"Fixture depot {lane}",items=[dict(description="Parcel",quantity=2)])
            delivery=Document(kind="delivery",**delivery_fields)
            delivery.reference=service.store.next_reference(db,owner,delivery)
            req=uuid4(); key=uuid5(owner,"delivery:"+req.hex)
            service.store.save(db,owner,archive.Save(data=delivery),create_id=key)
            docs={}
            for kind in ("invoice","quotation"):
                doc=Document(kind=kind,company=delivery.company,party=customer.name,customer_id=customer_id,
                    issued=ISSUED,detail="2026-02-01",items=[dict(description="Synthetic service",quantity=1,price="25.00")])
                doc.reference=service.store.next_reference(db,owner,doc)
                k=service.store.save(db,owner,archive.Save(data=doc,track=kind=="invoice"))["id"]
                docs[kind]=(k,doc)
            quote_id,quote=docs["quotation"]
            assert service.store.assign(db,owner,quote_id,archive.Assignment(
                reviewer=addresses[2*lane+1],revision=1))=={"status":"pending"}
            # Local historic payable, not a payment or financial provider call.
            posted=service.ledger.post(db,owner,accounting.Entry(kind="bill",reference=f"SYN-BILL-{lane}",
                description="Synthetic retained bill",day=date.fromisoformat(ISSUED),currency="LSL",
                amount="12.50",supplier=supplier_id,due=date(2026,2,1)))
            rows.append(dict(owner=owner,reviewer=reviewer,delivery=delivery,delivery_id=key,request=req,
                delivery_fields=delivery_fields,invoice=docs["invoice"],quote=docs["quotation"],
                bill=posted["id"],supplier=supplier_id,customer=customer_id))
    return rows


def retained(service,client,peer,other,root,row):
    # Product API reaches the actual encrypted archive and tracked state.
    for name,item in (("invoice",row["invoice"]),("quote",row["quote"])):
        key,doc=item
        result=checked(client.get(root+"/documents/"+str(key)))
        assert result == dict(id=str(key),revision=1,tracked=name=="invoice",data=doc.model_dump(mode="json"))
        checked(peer.get(root+"/documents/"+str(key)),404)
        checked(other.get(root+"/documents/"+str(key)),403)
    request=str(row["request"]); delivery_id=str(row["delivery_id"])
    receipt=checked(client.get(root+"/delivery-notes/receipt",params={"request_id":request}))
    assert receipt==dict(row["delivery_fields"],tenant_id=root.rsplit("/",1)[-1],owner_id=str(row["owner"]),
        request_id=request,id=delivery_id,revision=1,reference=row["delivery"].reference)
    checked(peer.get(root+"/delivery-notes/receipt",params={"request_id":request}),404)
    # No standalone route exists yet for review queue and native mailbox
    # accounts. Read the real native engine under the restricted service
    # role, not a mock or invented HTTP route, and keep this limitation explicit.
    with service.sessions() as db:
        own_queue=service.store.review_queue(db,row["owner"])["items"]
        reviewer_queue=service.store.review_queue(db,row["reviewer"])["items"]
        quote_id=row["quote"][0]
        assert len(own_queue)==len(reviewer_queue)==1
        assert own_queue[0]["id"]==reviewer_queue[0]["id"]==quote_id
        assert own_queue[0]["status"]==reviewer_queue[0]["status"]=="pending"
        assert own_queue[0]["assigned"] is False and reviewer_queue[0]["assigned"] is True
        source=service.store.assigned_source(db,row["reviewer"],quote_id,1)
        assert source.mailbox_id==row["owner"] and Document.model_validate_json(service.store.decrypt_secret(source.payload))==row["quote"][1]
        history=service.store.history(db,row["owner"],0)
        dashboard=service.store.dashboard(db,row["owner"])
        assert dashboard["outstanding"]=={"LSL":"25.00"} and len(dashboard["items"])==1
        assert dashboard["items"][0]["id"]==row["invoice"][0] and dashboard["items"][0]["payments"]==[]
        ledger=service.ledger.generate(db,row["owner"],accounting.Period(month=date(2026,1,1)))
        assert ledger["totals"]["LSL"]["Receivables"]=="25.00"
        assert ledger["totals"]["LSL"]["Payables"]=="12.50"
        assert len(ledger["items"])==1 and ledger["items"][0]["id"]==str(row["bill"])
        assert ledger["items"][0]["kind"]=="bill" and ledger["items"][0]["amount"]=="12.50"
        assert service.store.dashboard(db,row["reviewer"])["items"]==[]
        assert service.ledger.generate(db,row["reviewer"],accounting.Period(month=date(2026,1,1)))["items"]==[]
        return receipt,own_queue,reviewer_queue,history,dashboard,ledger


def exercise(secured):
    with disposable() as (fresh,pg),ExitStack() as stack:
        source,restored,auth,cross,reference=[fresh(PREFIX+"_"+suffix) for suffix in ("source","restore","auth","cross","reference")]
        for e in (source,restored,auth,cross,reference): stack.callback(e.dispose)
        tenants=[uuid4(),uuid4()]
        actors,owners=[[uuid4() for _ in range(5)] for _ in range(2)]
        fixture=CompositeFixtureLogin(PRODUCT,auth,secured=secured)
        tokens=[]
        for lane,tenant in enumerate(tenants):
            if secured:
                fixture.provision_and_sign_in(tenant,uuid4(),"policy-maker",["guard.request"])
                fixture.provision_and_sign_in(tenant,uuid4(),"policy-approver",["guard.review"])
            tokens.append(fixture.provision_and_sign_in(tenant,actors[2*lane],"writer",["documents.read","documents.write"]))
            tokens.append(fixture.provision_and_sign_in(tenant,actors[2*lane+1],"reviewer",
                    ["documents.read"]+([fixture.policy_right] if secured else [])))
        inactive=fixture.provision_and_sign_in(tenants[0],actors[4],"inactive",["documents.read"])
        initialize(cross,"office")
        cross_login=ProductLogin("office",cross)
        secret=token_urlsafe(24)
        cross_login.provision(str(tenants[0]),str(actors[0]),"foreign",["documents.read","documents.write"],password=secret)
        foreign=cross_login.local(str(tenants[0]),"foreign",secret)["token"]
        stack.callback(lambda:cross_login.logout(foreign))
        cipher=Fernet(Fernet.generate_key());key=token_bytes(32)
        digest=lambda value:hmac_new(key,value.encode(),sha256).hexdigest()
        origin_service=make_service(source,cipher,digest)
        worker_calls=[];quote_calls=[];down=[False]
        def worker(url,*,data,timeout):
            assert url=="http://unused.invalid/v1/documents/totals" and timeout==5
            if data=={"tax":"0","items":"1:25.00:0"}:
                worker_calls.append(down[0])
                totals={"gross":"25.00","deductions":"0.00","tax":"0.00","total":"25.00"}
            elif data=={"tax":"15.00","items":"2:12.50:0;1:0.05:0"}:
                quote_calls.append(down[0])
                totals={"gross":"25.05","deductions":"0.00","tax":"3.76","total":"28.81"}
            else:
                raise AssertionError("Unexpected synthetic totals fixture")
            if down[0]:
                raise ConnectError("Synthetic totals unavailable")
            return Response(200,json=totals,request=Request("POST",url))
        stack.enter_context(patch("ithute_document_engine.documents.httpx.post",side_effect=worker))
        rows=seed(source,origin_service,tenants,actors,owners)
        assert worker_calls==[False]*4
        def root(lane):return ROOT+"/tenants/"+str(tenants[lane])
        with _loopback(make_app(fixture.login,origin_service,tenants)) as origin,ExitStack() as temp:
            c=[temp.enter_context(Client(base_url=origin,trust_env=False,timeout=10,headers=headers(t))) for t in tokens]
            prior=[retained(origin_service,c[2*i],c[2*i+1],c[2*(1-i)],root(i),rows[i]) for i in range(2)]
        before=snapshot(source)
        assert set(before)=={(PRODUCT,t) for t in NAMES} and all(before.values())
        partial=rehearse_partial(fresh,pg,source,PREFIX,PRODUCT,"imail_activity",before)
        # Migrate only the existing populated synthetic source, with all its
        # exact encrypted data, historical owner receipts and ACLs unchanged.
        plan=migrations.PLAN
        role,password=role_before_upgrade(source,PRODUCT)
        with source.begin() as db:
            # Existing scoped GET takes a PostgreSQL row lock; grant the same
            # single id-column lock right as the restored operator fixture.
            db.exec_driver_sql(f"GRANT UPDATE (id) ON {PRODUCT}.mailboxes TO {role}")
            for name in (reference.url.database,restored.url.database,auth.url.database,cross.url.database):
                db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {ident(name)} FROM PUBLIC")
        migration_runtime=create_engine(source.url.set(username=role,password=password),hide_parameters=True)
        stack.callback(migration_runtime.dispose)
        with migration_runtime.connect() as db:
            assert not db.scalar(text("SELECT has_column_privilege(current_user,:tbl,'subject','UPDATE')"),{"tbl":PRODUCT+".mailboxes"})
            assert not db.scalar(text("SELECT has_schema_privilege(current_user,:schema,'CREATE')"),{"schema":PRODUCT})
            for name in (reference.url.database,restored.url.database,auth.url.database,cross.url.database):
                assert not db.scalar(text("SELECT has_database_privilege(current_user,:name,'CONNECT')"),{"name":name})
        def reopen(engine):
            service=make_service(engine,cipher,digest)
            with _loopback(make_app(fixture.login,service,tenants)) as local,ExitStack() as temp:
                c=[temp.enter_context(Client(base_url=local,trust_env=False,timeout=10,headers=headers(t))) for t in tokens]
                return [retained(service,c[2*i],c[2*i+1],c[2*(1-i)],root(i),rows[i]) for i in range(2)]
        _,verified_reference,journal,source_acl=migrate_versions(
            plan,migrations.prepare_reference,source,reference,migration_runtime,reopen)
        assert reopen(migration_runtime)==prior and worker_calls==[False]*4
        def persisted(engine):
            # Preserve the original exact business table assertions while
            # independently checking every journal row at every checkpoint.
            all_rows=snapshot(engine)
            assert set(k for k in all_rows if k[0]==plan.journal_schema)=={(plan.journal_schema,JOURNAL)}
            assert history(engine,plan)==journal
            return {k:v for k,v in all_rows.items() if k[0]!=plan.journal_schema}
        assert persisted(source)==before
        pg("pg_dump","-Fc","--schema="+PRODUCT,"--schema="+plan.journal_schema,
           "-f","documents.dump",PREFIX+"_source")
        pg("pg_restore","-e","-1","-d",PREFIX+"_restore","documents.dump")
        assert persisted(restored)==before
        assert native_schema_permissions(restored,PRODUCT)==source_acl
        assert not apply(restored,plan,verified_reference,2) and history(restored,plan)==journal
        migration_runtime.dispose()
        old=tokens[0]
        login,renewed,auth_dbs=fixture.recover(fresh,pg,stack,service_partial=partial)
        tokens,inactive=[renewed[t] for t in tokens],renewed[inactive]
        runtime=stack.enter_context(restricted(restored,(PREFIX+"_source",PREFIX+"_auth",PREFIX+"_cross",reference.url.database,partial,*auth_dbs)))
        runtime_history_denied(runtime,plan)
        service=make_service(runtime,cipher,digest);lost=[]
        origin=stack.enter_context(_loopback(make_app(login,service,tenants,lost=lost)))
        clients=[stack.enter_context(Client(base_url=origin,trust_env=False,timeout=10,headers=headers(t))) for t in tokens]
        with Client(base_url=origin,trust_env=False,timeout=10) as anon:
            path=root(0)+"/documents/"+str(rows[0]["invoice"][0])
            for token in (None,old,foreign):
                checked(anon.get(path,headers=headers(token) if token else {}),401)
            checked(anon.get(path,headers=headers(inactive)),403)
        with _loopback(make_app(login,service,tenants,licensed=False)) as expired:
            with Client(base_url=expired,trust_env=False,headers=headers(tokens[0])) as c:
                checked(c.get(root(0)+"/documents/"+str(rows[0]["invoice"][0])),403)
        down[0]=True
        for i in range(2):
            assert retained(service,clients[2*i],clients[2*i+1],clients[2*(1-i)],root(i),rows[i])==prior[i]
        assert persisted(restored)==before and worker_calls==[False]*4
        receipts=[]
        lane_before=before
        for lane,row in enumerate(rows):
            client,peer=clients[2*lane:2*lane+2]
            path=root(lane)+"/delivery-notes"
            # The actual provider failure is confined to a synthetic quotation.
            rejected=checked(client.post(root(lane)+"/documents",json={"data":row["quote"][1].model_dump(mode="json")}),503)
            assert rejected=={"detail":"Cannot verify document totals"} and persisted(restored)==lane_before
            original=checked(client.get(path))
            assert original["owner_id"]==str(row["owner"]) and original["tenant_id"]==str(tenants[lane])
            fields=dict(row["delivery_fields"],detail=f"Restored delivery {lane}",
                items=[dict(description=f"Parcel {lane}",quantity=3+lane)])
            payload=dict(original,**fields)
            checked(peer.post(path,json=payload),403)
            checked(clients[2*(1-lane)].post(path,json=payload),403)
            current=persisted(restored)
            if lane==0:
                with restored.begin() as db:
                    db.exec_driver_sql(f"ALTER TABLE {PRODUCT}.imail_activity ADD CONSTRAINT synthetic_document_rollback CHECK(mailbox_id <> '{row['owner']}') NOT VALID")
                result=checked(client.post(path,json=payload),503)
                assert result=={"detail":"Delivery save unconfirmed. Check the stored reference"}
                checked(client.get(path+"/receipt",params={"request_id":original["request_id"]}),404)
                assert persisted(restored)==current
                with restored.begin() as db:
                    db.exec_driver_sql(f"ALTER TABLE {PRODUCT}.imail_activity DROP CONSTRAINT synthetic_document_rollback")
                gate=Barrier(2)
                def submit(index):
                    gate.wait(timeout=10)
                    with Client(base_url=origin,trust_env=False,timeout=10,headers=headers(tokens[0])) as contender:
                        return contender.post(path,json=payload)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    results=list(pool.map(submit,(0,1)))
                returned=[checked(r) for r in results]
                assert returned[0]==returned[1]
            else:
                assert checked(client.post(path,json=payload,headers={"X-Synthetic-Lost":"1"}),503)=={"detail":"Synthetic committed response unavailable"}
                returned=None
            receipt=checked(client.get(path+"/receipt",params={"request_id":original["request_id"]}))
            key=str(uuid5(row["owner"],"delivery:"+UUID(original["request_id"]).hex))
            expected=dict(payload,id=key,revision=1,reference="DLV-2026-000002")
            assert receipt==expected
            summary={k:expected[k] for k in ("id","revision","reference","owner_id","tenant_id","request_id")}
            if returned: assert returned[0]==summary
            assert checked(client.post(path,json=payload))==summary
            checked(client.post(path,json=dict(payload,detail="Conflicting replay")),409)
            checked(peer.get(path+"/receipt",params={"request_id":original["request_id"]}),404)
            expected_doc=Document(kind="delivery",reference=expected["reference"],**fields).model_dump(mode="json")
            receipts.append(dict(receipt,expected_document=expected_doc))
            lane_before=persisted(restored)
        final=persisted(restored)
        assert reconcile(before,final,receipts,service.store.decrypt_secret)==2 and persisted(source)==before
        assert lost==[200] and worker_calls==[False]*4+[True]*2
        # Extend the already reconciled delivery state with independently
        # confirmed priced quotations. Preserve every previous assertion.
        quote_before=final; quote_receipts=[]
        totals={"gross":"25.05","deductions":"0.00","tax":"3.76","total":"28.81"}
        for lane,row in enumerate(rows):
            client,peer=clients[2*lane:2*lane+2]
            path=root(lane)+"/quotations"
            scope=checked(client.get(path))
            fields=dict(company=f"Fixture issuer {lane}",party=f"Fixture quotation {lane}",
                issued=ISSUED,detail="2026-02-01",currency="LSL",tax="15.00",
                items=[dict(description="Synthetic wrapping",quantity=2,price="12.50"),
                       dict(description="Label",quantity=1,price="0.05")])
            payload=dict(scope,**fields); query={"request_id":scope["request_id"]}
            assert scope["tenant_id"]==str(tenants[lane]) and scope["owner_id"]==str(row["owner"])
            current=persisted(restored)
            checked(client.get(path+"/receipt",params=query),404)
            checked(peer.post(path,json=payload),403)
            checked(clients[2*(1-lane)].post(path,json=payload),403)
            with _loopback(make_app(login,service,tenants,licensed=False)) as expired:
                with Client(base_url=expired,trust_env=False,headers=headers(tokens[2*lane])) as c:
                    checked(c.get(path),403);checked(c.post(path,json=payload),403)
            down[0]=True
            checked(client.post(path,json=payload),503)
            checked(client.get(path+"/receipt",params=query),404)
            assert persisted(restored)==current
            down[0]=False
            if lane==0:
                with restored.begin() as db:
                    db.exec_driver_sql(f"ALTER TABLE {PRODUCT}.imail_activity ADD CONSTRAINT synthetic_quote_rollback CHECK(mailbox_id <> '{row['owner']}') NOT VALID")
                checked(client.post(path,json=payload),503)
                checked(client.get(path+"/receipt",params=query),404)
                assert persisted(restored)==current
                with restored.begin() as db:
                    db.exec_driver_sql(f"ALTER TABLE {PRODUCT}.imail_activity DROP CONSTRAINT synthetic_quote_rollback")
                gate=Barrier(2)
                def submit_quote(index):
                    gate.wait(timeout=10)
                    with Client(base_url=origin,trust_env=False,timeout=10,headers=headers(tokens[0])) as contender:
                        return contender.post(path,json=payload)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    responses=[checked(r) for r in pool.map(submit_quote,(0,1))]
                assert responses[0]==responses[1]
            else:
                checked(client.post(path,json=payload,headers={"X-Synthetic-Lost":"1"}),503)
                responses=None
            down[0]=True
            receipt=checked(client.get(path+"/receipt",params=query))
            key=str(uuid5(row["owner"],"quotation:"+UUID(scope["request_id"]).hex))
            expected=dict(payload,id=key,revision=1,reference="QTN-2026-000002",totals=totals)
            assert receipt==expected
            if responses: assert responses[0]==expected
            assert checked(client.post(path,json=payload))==expected
            checked(client.post(path,json=dict(payload,tax="0")),409)
            checked(peer.get(path+"/receipt",params=query),404)
            checked(clients[2*(1-lane)].get(path+"/receipt",params=query),403)
            doc=Document(kind="quotation",reference=expected["reference"],**fields).model_dump(mode="json")
            assert checked(client.get(root(lane)+"/documents/"+key))==dict(id=key,revision=1,tracked=False,data=doc)
            quote_receipts.append(dict(receipt,expected_document=doc))
        final=persisted(restored)
        assert reconcile(quote_before,final,quote_receipts,service.store.decrypt_secret,kind="quotation")==2
        assert persisted(source)==before and lost==[200,200]
        assert worker_calls==[False]*4+[True]*2 and quote_calls==[True,False,False,True,False]
        events=fixture.retire()
        checked(clients[0].get(root(0)+"/quotations/receipt",params={"request_id":quote_receipts[0]["request_id"]}),401)
        checked(clients[0].get(root(0)+"/documents/"+str(rows[0]["invoice"][0])),401)
        assert persisted(restored)==final
        print(json.dumps(dict(product=PRODUCT,security=secured,service_tables=len(NAMES),
            complete_restore=True,native_migration_history_events=len(journal),native_indexes=len(plan.indexes),complete_auth_restore=True,restored_actor_count=len(fixture.actors),
            reconciled_security_events=events,incomplete_archive_rejected=True,incomplete_auth_quarantined=True,
            unchanged_source=True,ancillary_history_receipts=len(prior),exact_reconciled_deliveries=2,exact_reconciled_quotations=2,
            competing_same_request_saves=2,committed_lost_replies=1,provider_outage_checks=2,
            quotation_same_request_races=2,quotation_lost_replies=1,quotation_outage_checks=2,
            atomic_rollback=True,zero_extra_replay_writes=True,external_actions=0),sort_keys=True),flush=True)


if __name__=="__main__":
    if not __debug__: raise RuntimeError("Assertions must remain enabled")
    for secured in (False,True): exercise(secured)
