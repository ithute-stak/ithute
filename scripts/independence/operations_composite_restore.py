"""Complete isolated Operations store and independently restored local logins.

The only observations are generated synthetic fixtures. Remote collection,
commands, real infrastructure, communications and deployment are not used.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
import json
from secrets import token_hex, token_urlsafe
from threading import Barrier
from time import time
from uuid import uuid4

from fastapi.responses import JSONResponse
from httpx import Client
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from ithute_operations import create_app, storage as m
from ithute_operations.service import Observation, Operations, Policy
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import initialize, ProductLogin
from .composite_fixture_login import CompositeFixtureLogin
from .measure_tenant_sessions import _loopback
from .operations_composite_delta import reconcile
from .rehearse import disposable, snapshot
from .workload_archive import rehearse_partial

PRODUCT, PREFIX = "operations", "operations_archive"
STAMP = datetime(2026, 1, 1, tzinfo=timezone.utc)
TABLES = {"accounts", "servers", "samples", "incidents", "reviews", "audit"}


def checked(response, status=200):
    assert response.status_code == status, (response.request.method, response.request.url.path,
                                             response.status_code)
    if status in (200, 202):
        assert "no-store" in response.headers["cache-control"]
    return response.json()


def header(token):
    return {"Authorization": "Bearer "+token}


@contextmanager
def restricted(engine, forbidden):
    role, password = "operations_composite_fixture", token_hex(32)
    assert engine.url.database == PREFIX+"_restore" and engine.url.host == "127.0.0.1"
    with engine.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{password}'")
        db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {PREFIX}_restore FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE {PREFIX}_restore TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA operations TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA operations TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (tenant_id) ON operations.accounts TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (cpu_alert_percent, memory_alert_percent, disk_alert_percent, offline_alert_minutes) ON operations.servers TO {role}")
        db.exec_driver_sql(f"GRANT UPDATE (status) ON operations.incidents TO {role}")
        db.exec_driver_sql(f"GRANT INSERT ON operations.audit TO {role}")
    runtime = create_engine(engine.url.set(username=role, password=password), hide_parameters=True)
    try:
        with runtime.connect() as db:
            assert not db.scalar(text("SELECT rolsuper OR rolcreaterole OR rolcreatedb FROM pg_roles WHERE rolname=current_user"))
            assert not db.scalar(text("SELECT has_schema_privilege(current_user,'operations','CREATE')"))
            for name in forbidden:
                assert not db.scalar(text("SELECT has_database_privilege(current_user,:name,'CONNECT')"), {"name":name})
            for table in TABLES:
                for op in ("DELETE", "TRUNCATE", "UPDATE"):
                    assert not db.scalar(text("SELECT has_table_privilege(current_user,:table,:op)"),
                                         {"table":"operations."+table, "op":op})
                if table != "audit":
                    assert not db.scalar(text("SELECT has_table_privilege(current_user,:table,'INSERT')"),
                                         {"table":"operations."+table})
            for table, column in (("servers", "tenant_id"), ("servers", "hostname"), ("incidents","server_id")):
                assert not db.scalar(text("SELECT has_column_privilege(current_user,:table,:col,'UPDATE')"),
                                     {"table":"operations."+table,"col":column})
        yield runtime
    finally:
        runtime.dispose()


def app_for(login, engine, tenants, calls, *, licensed=True, lost=None):
    def provider(*args):
        calls.append("unexpected observation")
        raise AssertionError("External observation prohibited")
    app = create_app(verify=login, service=Operations(sessionmaker(engine), provider,
        Policy(backup_max_age_seconds=3600, backup_offsite_max_age_seconds=3600,
               backup_require_offsite=False, operations_slo_target=0.99)))
    ProductLicenses(PRODUCT, {"fixture": {PRODUCT: ["monitor"]}}, [
        Subscription(str(org), "fixture", "active", 0, int(time())+1800 if licensed else 1)
        for org in tenants], required={right:"monitor" for right in
        ("operations.read","operations.manage","operations.review","operations.collect")}).install(app)
    if lost is not None:
        @app.middleware("http")
        async def unavailable(request, call_next):
            result = await call_next(request)
            if (request.method == "POST" and request.url.path.endswith("/incident-review")
                    and request.headers.get("X-Synthetic-Lost") == "1" and result.status_code == 200):
                lost.append(200)
                return JSONResponse({"detail":"Synthetic committed response unavailable"}, status_code=503)
            return result
    return app


def seed(source, tenants, writers):
    m.initialize(source)
    fixtures = []
    with source.begin() as db:
        for lane, tenant in enumerate(tenants):
            server, incident, resolved = uuid4(), uuid4(), uuid4()
            db.execute(m.Account.__table__.insert(), dict(tenant_id=tenant))
            db.execute(m.Server.__table__.insert(), dict(id=server, tenant_id=tenant,
                name=f"Fixture monitored {lane}", hostname="monitored.example.invalid",
                region="isolated", roles_json='["storage"]', status="active",
                cpu_alert_percent=80, memory_alert_percent=85, disk_alert_percent=90,
                offline_alert_minutes=5+lane))
            observations = [Observation(tenant_id=tenant, server_id=server,
                observed_at=STAMP+timedelta(minutes=index), cpu=10+lane+index,
                memory=20+lane, disks=[30+lane], docker_installed=False,
                docker_reachable=False, backup_finished=STAMP, backup_success=True,
                repository_healthy=True, applications={"fixture":"ok"}) for index in range(2)]
            for value in observations:
                db.execute(m.Sample.__table__.insert(), dict(server_id=server,
                    observed_at=value.observed_at, evidence=value.model_dump(mode="json")))
            for key, status in ((incident,"open"), (resolved,"resolved")):
                db.execute(m.Incident.__table__.insert(), dict(id=key, server_id=server,
                    code="fixture_alert", severity="warning", message=f"Synthetic alert {lane}",
                    status=status, opened_at=STAMP,
                    resolved_at=STAMP+timedelta(minutes=1) if status=="resolved" else None))
                db.execute(m.Audit.__table__.insert(), dict(id=uuid4(), server_id=server,
                    actor=writers[lane], reference=key, action="incident.open", created_at=STAMP))
            db.execute(m.Audit.__table__.insert(), dict(id=uuid4(), server_id=server,
                actor=writers[lane], reference=resolved, action="incident.resolve",
                created_at=STAMP+timedelta(minutes=1)))
            db.execute(m.Audit.__table__.insert(), dict(id=uuid4(), server_id=server,
                actor=writers[lane], reference=server, action="server.register", created_at=STAMP))
            fixtures.append(dict(server=str(server), incident=str(incident), resolved=str(resolved),
                samples=[v.model_dump(mode="json") for v in reversed(observations)],
                prior=dict(request_id=str(uuid4()), name=f"Fixture disabled {lane}",
                    hostname="disabled.example.invalid", region="isolated", role="backup"),
                review=str(uuid4())))
    return fixtures


def exercise(secured):
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored, auth, cross = [fresh(PREFIX+"_"+suffix)
                                       for suffix in ("source","restore","auth","cross")]
        for engine in (source, restored, auth, cross):
            stack.callback(engine.dispose)
        tenants, writers, reviewers = [[uuid4(),uuid4()] for _ in range(3)]
        fixture = CompositeFixtureLogin(PRODUCT, auth, secured=secured)
        rights = ["operations.read","operations.manage","operations.review"]
        tokens = []
        for lane, tenant in enumerate(tenants):
            if secured:
                fixture.provision_and_sign_in(tenant, uuid4(), "policy-maker", ["guard.request"])
                fixture.provision_and_sign_in(tenant, uuid4(), "policy-approver", ["guard.review"])
            tokens.append(fixture.provision_and_sign_in(tenant, writers[lane], "writer", rights))
            tokens.append(fixture.provision_and_sign_in(tenant, reviewers[lane], "reviewer", rights))
        limited = fixture.provision_and_sign_in(tenants[0], uuid4(), "reader", ["operations.read"])
        initialize(cross, "hardware")
        different = ProductLogin("hardware", cross)
        secret = token_urlsafe(24)
        different.provision(str(tenants[0]), str(writers[0]), "fixture-foreign", rights, password=secret)
        foreign_token = different.local(str(tenants[0]), "fixture-foreign", secret)["token"]
        def close_foreign():
            different.logout(foreign_token)
            assert different.resolve(foreign_token) is None
        stack.callback(close_foreign)
        rows = seed(source, tenants, writers)
        calls = []
        def root(lane):
            return f"/api/v1/{PRODUCT}/tenants/{tenants[lane]}"
        def server(lane):
            return root(lane)+"/servers/"+rows[lane]["server"]
        def status_path(lane, key="incident"):
            return server(lane)+"/incidents/"+rows[lane][key]+"/status"
        def compare_history(client, lane, receipt):
            row = rows[lane]
            assert checked(client.get(root(lane)+"/inventory-registration",
                       params={"request_id":row["prior"]["request_id"]})) == receipt
            assert checked(client.get(server(lane)+"/history")) == row["samples"]
            reviews = checked(client.get(server(lane)+"/reviews"))
            assert len(reviews) == 1 and reviews[0]["request_id"] == row["review"]
            assert reviews[0]["kind"] == "agent.ping" and reviews[0]["payload"] == {}
            assert reviews[0]["actor"] == str(writers[lane])
            closed = checked(client.get(status_path(lane,"resolved")))
            assert closed["status"] == "resolved" and closed["revision"] == 2
            return reviews, closed

        receipts, history = [], []
        with _loopback(app_for(fixture.login, source, tenants, calls)) as origin:
            for lane in range(2):
                row = rows[lane]
                with Client(base_url=origin, trust_env=False, timeout=10, headers=header(tokens[2*lane])) as client:
                    receipt = checked(client.post(root(lane)+"/inventory-registration", json=row["prior"]))
                    assert receipt == dict(row["prior"], tenant_id=str(tenants[lane]),
                                 server_id=row["prior"]["request_id"], status="disabled", audit_id=receipt["audit_id"])
                    # This is a stored, pending local review only. No agent is
                    # connected and neither a ping nor command is executed.
                    assert checked(client.put(server(lane)+"/reviews/"+row["review"],
                        json={"kind":"agent.ping", "payload":{}}), 202) == {"status":"pending","executed":False}
                    receipts.append(receipt)
                    history.append(compare_history(client,lane,receipt))
        before = snapshot(source)
        assert set(before) == {(PRODUCT, table) for table in TABLES} and all(before.values())
        partial = rehearse_partial(fresh,pg,source,PREFIX,PRODUCT,"audit",before)
        pg("pg_dump","-Fc","--schema="+PRODUCT,"-f","operations.dump",PREFIX+"_source")
        pg("pg_restore","-e","-1","-d",PREFIX+"_restore","operations.dump")
        assert snapshot(restored) == before
        old = tokens[0]
        login, renewed, auth_dbs = fixture.recover(fresh,pg,stack,service_partial=partial)
        tokens, limited = [renewed[t] for t in tokens], renewed[limited]
        runtime = stack.enter_context(restricted(restored,(PREFIX+"_source",PREFIX+"_auth",
                                              PREFIX+"_cross",partial,*auth_dbs)))
        lost = []
        origin = stack.enter_context(_loopback(app_for(login,runtime,tenants,calls,lost=lost)))
        clients = [stack.enter_context(Client(base_url=origin,trust_env=False,timeout=10,headers=header(t))) for t in tokens]
        low = stack.enter_context(Client(base_url=origin,trust_env=False,timeout=10,headers=header(limited)))
        with Client(base_url=origin,trust_env=False) as unauth:
            for token in (None,old,foreign_token):
                checked(unauth.get(status_path(0),headers=header(token) if token else {}),401)
        with _loopback(app_for(login,runtime,tenants,calls,licensed=False)) as expired:
            with Client(base_url=expired,trust_env=False,headers=header(tokens[0])) as client:
                checked(client.get(status_path(0)),403)
        expected = []
        for lane,row in enumerate(rows):
            client, peer = clients[2*lane:2*lane+2]
            assert compare_history(client,lane,receipts[lane]) == history[lane]
            checked(peer.get(root(lane)+"/inventory-registration",params={"request_id":row["prior"]["request_id"]}),404)
            checked(clients[2*(1-lane)].get(status_path(lane)),403)
            checked(client.get(root(lane)+"/servers/"+rows[1-lane]["server"]+"/history"),404)
            reviewed = checked(client.get(root(lane)+"/incident-review",params={"hostname":"monitored.example.invalid"}))
            assert len(reviewed)==1 and reviewed[0]["incident_id"]==row["incident"] and reviewed[0]["revision"]==1
            intent=reviewed[0]
            assert intent["tenant_id"]==str(tenants[lane]) and intent["server_id"]==row["server"]
            path=root(lane)+"/incident-review"
            checked(low.post(path,json=intent),403)
            checked(client.post(path,json=dict(intent,revision=2)),409)
            current=snapshot(restored)
            if lane==0:
                with restored.begin() as db:
                    db.exec_driver_sql(f"ALTER TABLE operations.audit ADD CONSTRAINT synthetic_composite_rollback CHECK(reference <> '{row['incident']}' OR action <> 'incident.acknowledge') NOT VALID")
                checked(client.post(path,json=intent),503)
                assert snapshot(restored)==current
                with restored.begin() as db:
                    db.exec_driver_sql("ALTER TABLE operations.audit DROP CONSTRAINT synthetic_composite_rollback")
                gate=Barrier(2)
                def contender(idx):
                    gate.wait(timeout=10)
                    with Client(base_url=origin,trust_env=False,timeout=10,headers=header(tokens[idx])) as contender_http:
                        return contender_http.post(path,json=intent)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    results=list(pool.map(contender,(0,1)))
                assert sorted(x.status_code for x in results)==[200,409]
                winner=next(i for i,value in enumerate(results) if value.status_code==200)
                assert results[winner].json()["status"]=="acknowledged"
                ack_actor=str((writers[0],reviewers[0])[winner])
            else:
                result=client.post(path,json=intent,headers={"X-Synthetic-Lost":"1"})
                assert result.status_code==503 and result.json()=={"detail":"Synthetic committed response unavailable"}
                ack_actor=str(writers[lane])
            status=checked(client.get(status_path(lane)))
            assert status == dict(tenant_id=str(tenants[lane]),server_id=row["server"],
                incident_id=row["incident"],hostname="monitored.example.invalid",
                code="fixture_alert",status="acknowledged",revision=2)
            checked(client.post(path,json=intent),409)
            endpoint=root(lane)+"/thresholds"
            old_limits=checked(client.get(endpoint,params={"hostname":"monitored.example.invalid"}))
            assert old_limits["server_id"]==row["server"] and old_limits["revision"]==0
            updated=dict(old_limits["limits"],offline_alert_minutes=old_limits["limits"]["offline_alert_minutes"]+1)
            change=dict(server_id=row["server"],hostname=old_limits["hostname"],revision=0,
                        previous=old_limits["limits"],limits=updated)
            checked(low.post(endpoint,json=change),403)
            assert checked(client.post(endpoint,json=change)) == dict(old_limits,revision=1,limits=updated)
            checked(client.post(endpoint,json=change),409)
            assert checked(peer.get(endpoint,params={"hostname":"monitored.example.invalid"})) == dict(old_limits,revision=1,limits=updated)
            assert compare_history(client,lane,receipts[lane])==history[lane]
            expected.append(dict(server=row["server"],incident=row["incident"],tenant=str(tenants[lane]),
                limits=updated,ack_actor=ack_actor,threshold_actor=str(writers[lane])))
        final=snapshot(restored)
        assert reconcile(before,final,expected)==4 and snapshot(source)==before
        assert lost==[200] and not calls
        events=fixture.retire()
        checked(clients[0].get(status_path(0)),401)
        assert snapshot(restored)==final
        print(json.dumps(dict(product=PRODUCT,security=secured,service_tables=len(TABLES),
            complete_auth_restore=True,restored_actor_count=len(fixture.actors),
            reconciled_security_events=events,ancillary_history_receipts=len(history),
            exact_audit_changes=4,committed_lost_replies=1,conflicting_races=1,
            atomic_rollback=True,unchanged_source=True,complete_restore=True,
            incomplete_archive_rejected=True,incomplete_auth_quarantined=True,
            external_actions=0),sort_keys=True),flush=True)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions must remain enabled")
    for mode in (False,True):
        exercise(mode)
