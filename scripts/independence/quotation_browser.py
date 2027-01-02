"""Actual compiled quotation review, restored restricted storage, lost reply.

Every value is synthetic. The price verifier is a fixed simulated response
and outage, never a real provider or financial action. Chromium is isolated
by the existing allowlisted loopback-only runner.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from hmac import new as hmac_new
import json
from pathlib import Path
from secrets import token_bytes, token_urlsafe
from threading import Barrier
from time import time
from unittest.mock import patch
from uuid import UUID, uuid4, uuid5

from cryptography.fernet import Fernet
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from httpx import Client, ConnectError, Request, Response
from sqlalchemy import select

from ithute_business_documents import create_app, storage
from ithute_document_engine.documents import Document
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import initialize
from .browser_controls import (enter_field, reply, replace_focused_field,
    require_visible_review, run_local, sign_in, sign_out, type_focused_field)
from .documents_composite_restore import restricted, make_service, PREFIX
from .fixture_login import configured_fixture_login
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .reviewed_workload import additions, unchanged_except
from .reviewed_http_sessions import ReviewedHttpSessions

PRODUCT="business_documents"
ROOT="/api/v1/"+PRODUCT
BUILD=Path(__file__).resolve().parents[2]/"products/business_documents/frontend/build/web"
FIELDS=dict(company="Synthetic Issuer",party="Synthetic Buyer",issued="2026-12-10",
    detail="2026-12-20",currency="LSL",tax="15.00",
    items=[dict(description="Synthetic wrapping",quantity=2,price="12.50")])
TOTALS=dict(gross="25.00",deductions="0.00",tax="3.75",total="28.75")


def run(browser=True, *, secured=False):
    if browser:
        assert not secured
    with disposable() as (fresh, pg), ExitStack() as stack:
        source,restored,auth=[fresh(PREFIX+"_"+name) for name in ("source","restore","auth")]
        for engine in (source,restored,auth):stack.callback(engine.dispose)
        tenant,other_tenant,subject,peer,foreign,owner,peer_owner,foreign_owner=[uuid4() for _ in range(8)]
        storage.initialize(source); initialize(auth,PRODUCT)
        with source.begin() as db:
            db.execute(storage.Owner.__table__.insert(),[
                dict(id=oid,tenant_id=tid,subject=str(actor),address=f"{actor}@example.invalid",status="active")
                for tid,actor,oid in ((tenant,subject,owner),(tenant,peer,peer_owner),
                    (other_tenant,foreign,foreign_owner))])
            for name in (PREFIX+"_source",PREFIX+"_auth"):
                db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {name} FROM PUBLIC")
        native_sessions = None if browser else ReviewedHttpSessions(PRODUCT, auth, secured=secured)
        login = configured_fixture_login(PRODUCT,auth) if browser else native_sessions.login
        actors = {"operator":subject, "observer":peer, "foreign":foreign}
        permissions = {}
        password,peer_password,foreign_password=[token_urlsafe(24) for _ in range(3)]
        for tid,actor,name,secret,rights in (
            (tenant,subject,"operator",password,["documents.read","documents.write"]),
            (tenant,peer,"observer",peer_password,["documents.read"]),
            (other_tenant,foreign,"foreign",foreign_password,["documents.read","documents.write"])):
            login.provision(str(tid),str(actor),name,rights,password=secret)
            permissions[name] = rights
            if native_sessions is not None:
                native_sessions.enroll(tid,actor)
        key=token_bytes(32);cipher=Fernet(Fernet.generate_key())
        digest=lambda value:hmac_new(key,value.encode(),sha256).hexdigest()
        down=[False];calls=[];saves=[]
        def worker(url,*,data,timeout):
            assert url=="http://unused.invalid/v1/documents/totals" and timeout==5
            assert data=={"tax":"15.00","items":"2:12.50:0"}
            calls.append(down[0])
            if down[0]:raise ConnectError("Synthetic totals unavailable")
            return Response(200,json=TOTALS,request=Request("POST",url))
        stack.enter_context(patch("ithute_document_engine.documents.httpx.post",side_effect=worker))
        path=f"{ROOT}/tenants/{tenant}/quotations"
        def application(engine,*,lose=False,expired=False):
            service=make_service(engine,cipher,digest)
            app=create_app(verify=login,service=service)
            ProductLicenses(PRODUCT,{"fixture":{PRODUCT:["documents"]}},[
                Subscription(str(t),"fixture","active",0,2 if expired else int(time())+900) for t in (tenant,other_tenant)],
                required={"documents.read":"documents","documents.write":"documents"}).install(app)
            if lose:
                @app.middleware("http")
                async def unavailable(request,call_next):
                    response=await call_next(request)
                    if request.method=="POST" and request.url.path==path:
                        saves.append(response.status_code)
                        if response.status_code==200:
                            down[0]=True
                            return JSONResponse({"detail":"Synthetic lost reply"},503)
                    return response
            return app
        @contextmanager
        def acting(origin,tid=tenant,name="operator",secret=password):
            if native_sessions is not None:
                with native_sessions.acting(origin,tid,actors[name],name,secret,permissions[name]) as client:
                    yield client
                return
            token=login.local(str(tid),name,secret)["token"]
            try:
                with Client(base_url=origin,trust_env=False,timeout=10,
                            headers={"Authorization":"Bearer "+token}) as client:
                    yield client
            finally:
                login.logout(token);assert login.resolve(token) is None
        with _loopback(application(source)) as origin,acting(origin) as client:
            prior=client.get(path);assert prior.status_code==200
            earlier=client.post(path,json={**prior.json(),**FIELDS,"party":"Earlier synthetic buyer"})
            assert earlier.status_code==200 and earlier.json()["reference"]=="QTN-2026-000001"
        assert calls==[False]
        pg("pg_dump","-Fc","--schema=business_documents","-f","quote.dump",PREFIX+"_source")
        pg("pg_restore","-e","-1","-d",PREFIX+"_restore","quote.dump")
        before=snapshot(source); assert snapshot(restored)==before
        runtime=stack.enter_context(restricted(restored,(PREFIX+"_source",PREFIX+"_auth")))
        app=application(runtime,lose=True)
        if browser:
            app.mount("/",StaticFiles(directory=BUILD,html=True))
        origin=stack.enter_context(_loopback(app))
        def receipt_path(request):
            return path+"/receipt?request_id="+request["request_id"]
        def expected(request):
            return dict(request,id=str(uuid5(UUID(request["owner_id"]),"quotation:"+UUID(request["request_id"]).hex)),
                        revision=1,reference="QTN-2026-000002",totals=TOTALS)
        def verify_saved(request, committed):
            expected_calls = [False, False] if browser else [False, True, False]
            with acting(origin,tenant,"observer",peer_password) as peer_client:
                assert peer_client.get(receipt_path(request)).status_code==404
            with acting(origin,other_tenant,"foreign",foreign_password) as foreign_client:
                assert foreign_client.get(receipt_path(request)).status_code==403
            with acting(origin) as client:
                assert client.get(receipt_path(request)).json()==expected(request)
                doc=client.get(f"{ROOT}/tenants/{tenant}/documents/{expected(request)['id']}")
                assert doc.status_code==200 and not doc.json()["tracked"]
                assert doc.json()["data"]==Document(kind="quotation",reference="QTN-2026-000002",**FIELDS).model_dump(mode="json")
            assert saves==[200] and calls==expected_calls and down[0]
            assert snapshot(restored)==committed and snapshot(source)==before
            unchanged_except(before,committed,{(PRODUCT,n) for n in ("imail_archive","imail_series","imail_activity")})
            [record]=additions(before,committed,(PRODUCT,"imail_archive"),1)
            [event]=additions(before,committed,(PRODUCT,"imail_activity"),1)
            assert record["id"]==expected(request)["id"] and record["mailbox_id"]==str(owner)
            assert json.loads(cipher.decrypt(record["payload"].encode()))==doc.json()["data"]
            assert json.loads(cipher.decrypt(event["event"].encode()))==dict(action="Saved document",document=record["id"],revision=1,actor=str(owner))
            archive,series,*_=storage.tables
            with restored.connect() as db:
                assert len(db.execute(select(archive)).all())==2
                assert db.scalar(select(series.c.number))==2
        def exercise(page,*_):
            page.set_viewport_size({"width":900,"height":1500})
            token=sign_in(page,origin,ROOT,str(tenant),password,login)
            button=lambda label:page.get_by_role("button",name=label,exact=True)
            field=lambda label:page.locator(f'flt-semantics input[aria-label^="{label}"]')
            button("New quotation").click()
            enter_field(page,field("Issuing company"),FIELDS["company"],obscured=False)
            for label,value in (("Prepared for",FIELDS["party"]),("Issue date",FIELDS["issued"]),
                                ("Valid until",FIELDS["detail"])):
                page.keyboard.press("Tab");type_focused_field(page,value)
            # Currency is intentionally default LSL. The numeric tax field
            # has a real prefilled zero; replace it without an empty frame.
            field("Tax (%)").click();replace_focused_field(page,"0","15")
            page.keyboard.press("Enter");type_focused_field(page,FIELDS["items"][0]["description"])
            page.keyboard.press("Enter");replace_focused_field(page,"1","2")
            page.keyboard.press("Enter");type_focused_field(page,"12.50")
            with reply(page,origin,path,"GET") as ready:
                button("Review quotation").click()
            assert ready.value.status==200 and saves==[] and snapshot(restored)==before
            request={**ready.value.json(),**FIELDS}
            require_visible_review(page,button("Save quotation"),(
                "Check quotation details","2 × Synthetic wrapping · LSL 12.50 each",
                "Quoted total LSL 28.75","Tax LSL 3.75 (15.00%)"))
            with reply(page,origin,path,"POST") as save:
                button("Save quotation").click()
            assert save.value.status==503 and save.value.request.post_data_json==request
            committed=snapshot(restored)
            with reply(page,origin,receipt_path(request),"GET") as read:
                button("Check saved quotation").click()
            assert read.value.status==200 and read.value.json()==expected(request)
            button("New quotation").wait_for(state="visible")
            require_visible_review(page,button("New quotation"),(
                "Quotation QTN-2026-000002 matches your reviewed details. Reload the document list to open it.",))
            assert not button("Retry same quotation").count()
            sign_out(page,origin,ROOT,token,login)
            verify_saved(request, committed)
        if browser:
            run_local(ROOT,(origin,),exercise,[200,503,200])
        else:
            # An actual separate local HTTP application serves negative
            # cases and exact replays without the synthetic lost-reply shim.
            replay_origin=stack.enter_context(_loopback(application(runtime)))
            expired_origin=stack.enter_context(_loopback(application(runtime,expired=True)))
            with acting(expired_origin) as client:
                assert client.get(path).status_code==403
            with Client(base_url=replay_origin,trust_env=False,timeout=10) as client:
                assert client.get(path).status_code==401
            with acting(replay_origin,tenant,"observer",peer_password) as client:
                assert client.get(path).status_code==403
            with acting(replay_origin,other_tenant,"foreign",foreign_password) as client:
                assert client.get(path).status_code==403
            with acting(replay_origin) as client:
                preview=client.get(path)
                assert preview.status_code==200
                request={**preview.json(),**FIELDS}
                assert client.get(receipt_path(request)).status_code==404
                assert client.post(path,json={**request,"owner_id":str(peer_owner)}).status_code==403
                assert client.post(path,json={**request,"tax":"bad"}).status_code==422
                # A provider outage before commitment must not consume the
                # request ID, reference sequence, encrypted row or audit.
                down[0]=True
                assert client.post(path,json=request).status_code==503
                assert client.get(receipt_path(request)).status_code==404
                assert snapshot(restored)==before and calls==[False,True]
                down[0]=False
            with acting(origin) as client:
                assert client.post(path,json=request).status_code==503
                committed=snapshot(restored)
                recovered=client.get(receipt_path(request))
                assert recovered.status_code==200 and recovered.json()==expected(request)
                assert "no-store" in recovered.headers["cache-control"]
            verify_saved(request,committed)
            # Repeated exact requests on independent HTTP sessions, including
            # a different input with the same reference, cannot duplicate
            # numbering or call the now-unavailable totals worker.
            ready = Barrier(3)
            def repeat(party):
                with acting(replay_origin) as client:
                    ready.wait(timeout=10)
                    payload={**request,"party":party}
                    result=client.post(path,json=payload)
                    if party==request["party"]:
                        assert result.status_code==200 and result.json()==expected(request)
                    else:
                        assert result.status_code==409
            with ThreadPoolExecutor(max_workers=3) as pool:
                list(pool.map(repeat,(request["party"],"Conflicting synthetic buyer",request["party"])))
            assert snapshot(restored)==committed and snapshot(source)==before
            assert calls==[False,True,False] and saves==[200]
            with acting(replay_origin) as client:
                assert client.get(receipt_path(request)).json()==expected(request)
    if browser:
        print("Actual compiled quotation review, exact price/tax, committed 503 and read-only receipt; restored restricted archive preserved.",flush=True)
    else:
        print(f"Installed native quotation review, Security={secured}, outage rollback, exact lost receipt and concurrent replay passed",flush=True)


if __name__=="__main__":
    if not __debug__:raise RuntimeError("Assertions must remain enabled")
    run()
