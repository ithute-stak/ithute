"""Installed encrypted Business Documents workload on independently restored synthetic stores."""
from contextlib import ExitStack
from hashlib import sha256
from hmac import new as hmac_new
from secrets import token_bytes, token_urlsafe
from unittest.mock import patch
from uuid import uuid4, uuid5

from cryptography.fernet import Fernet
from fastapi.responses import JSONResponse
from httpx import Client, ConnectError, Request, Response

from ithute_document_engine.archive import Save
from ithute_document_engine.documents import Document
from ithute_shared.login import ProductLogin, initialize

from .composite_fixture_login import CompositeFixtureLogin
from .documents_composite_restore import (PRODUCT, PREFIX, ROOT, NAMES, headers, checked,
    make_app, make_service, restricted, retained, seed)
from .measure_delivery_receipt import reviewed_delivery
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .workload_archive import rehearse_partial

SIZE = 128


def exercise(*, secured, reverse):
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored, auth, cross = [fresh(PREFIX+"_"+suffix)
            for suffix in ("source", "restore", "auth", "cross")]
        for engine in (source, restored, auth, cross):
            stack.callback(engine.dispose)
        tenants = [uuid4(), uuid4()]
        actors, owners = [[uuid4() for _ in range(5)] for _ in range(2)]
        fixture = CompositeFixtureLogin(PRODUCT, auth, secured=secured)
        writers, readers = [], []
        for lane, tenant in enumerate(tenants):
            if secured:
                fixture.provision_and_sign_in(tenant, uuid4(), "policy-maker", ["guard.request"])
                fixture.provision_and_sign_in(tenant, uuid4(), "policy-approver", ["guard.review"])
            writers.append(fixture.provision_and_sign_in(tenant, actors[2*lane], "writer",
                                                        ["documents.read", "documents.write"]))
            readers.append(fixture.provision_and_sign_in(tenant, actors[2*lane+1], "reviewer",
                ["documents.read"] + ([fixture.policy_right] if secured else [])))
        inactive = fixture.provision_and_sign_in(tenants[0], actors[4], "inactive", ["documents.read"])
        initialize(cross, "office")
        foreign_login = ProductLogin("office", cross)
        password = token_urlsafe(24)
        foreign_login.provision(str(tenants[0]), str(actors[0]), "foreign",
                                ["documents.read", "documents.write"], password=password)
        foreign = foreign_login.local(str(tenants[0]), "foreign", password)["token"]
        stack.callback(lambda: foreign_login.logout(foreign) if foreign_login.resolve(foreign) else None)
        cipher, key = Fernet(Fernet.generate_key()), token_bytes(32)
        digest = lambda value: hmac_new(key, value.encode(), sha256).hexdigest()
        service = make_service(source, cipher, digest)
        worker_calls, unavailable, lost = [], [False], []
        def worker(url, *, data, timeout):
            assert url == "http://unused.invalid/v1/documents/totals" and timeout == 5
            assert data == {"tax":"0", "items":"1:25.00:0"}
            worker_calls.append(unavailable[0])
            if unavailable[0]:
                raise ConnectError("Synthetic totals unavailable")
            return Response(200, json={"gross":"25.00", "deductions":"0.00", "tax":"0.00",
                                      "total":"25.00"}, request=Request("POST",url))
        stack.enter_context(patch("ithute_document_engine.documents.httpx.post", side_effect=worker))
        history = seed(source, service, tenants, actors, owners)
        assert worker_calls == [False]*4
        # Preserve the complete previous invoice/quotation, assignments,
        # payable, directory and activity inventory. Add 128 delivery notes
        # for each of four independently owned mailboxes.
        rows = []
        for lane, owner in enumerate((owners[0], owners[2], owners[1], owners[3])):
            records = []
            with service.sessions() as db:
                for index in range(SIZE):
                    request = uuid4()
                    fields = dict(company="Synthetic", party=f"Fixture {lane}",
                                  detail=f"Warehouse {index}", issued="2026-12-30",
                                  items=[dict(description="Parcel", quantity=index+1)])
                    doc = Document(kind="delivery", **fields)
                    doc.reference = service.store.next_reference(db, owner, doc)
                    assert doc.reference == f"DLV-2026-{index+(2 if lane<2 else 1):06d}"
                    identity = uuid5(owner, "delivery:"+request.hex)
                    service.store.save(db, owner, Save(data=doc), create_id=identity)
                    records.append(dict(fields, tenant_id=str(tenants[lane%2]), owner_id=str(owner),
                        request_id=str(request), id=str(identity), revision=1, reference=doc.reference))
            rows.append(records)
        def root(lane):
            return ROOT+"/tenants/"+str(tenants[lane])
        def historical_reads(origin, current_service, tokens):
            with ExitStack() as clients:
                c = [clients.enter_context(Client(base_url=origin, trust_env=False, timeout=10,
                                                headers=headers(t))) for t in tokens]
                return [retained(current_service, c[i], c[i+2], c[1-i], root(i), history[i])
                        for i in range(2)]
        with _loopback(make_app(fixture.login, service, tenants)) as origin:
            prior = historical_reads(origin, service, writers+readers)
        before = snapshot(source)
        assert set(before) == {(PRODUCT, t) for t in NAMES} and all(before.values())
        archives = len(before[PRODUCT, "imail_archive"])
        assert archives == 2*5+4*SIZE
        partial = rehearse_partial(fresh, pg, source, PREFIX, PRODUCT, "imail_activity", before)
        pg("pg_dump", "-Fc", "--schema="+PRODUCT, "-f", "document-workload.dump", PREFIX+"_source")
        pg("pg_restore", "-e", "-1", "-d", PREFIX+"_restore", "document-workload.dump")
        assert snapshot(restored) == before
        obsolete = writers[0]
        login, renewed, auth_dbs = fixture.recover(fresh, pg, stack, service_partial=partial)
        tokens = [renewed[t] for t in writers+readers]
        inactive = renewed[inactive]
        runtime = stack.enter_context(restricted(restored, (PREFIX+"_source", PREFIX+"_auth",
            PREFIX+"_cross", partial, *auth_dbs)))
        current = make_service(runtime, cipher, digest)
        app = make_app(login, current, tenants)
        @app.middleware("http")
        async def lost_response(request, call_next):
            response = await call_next(request)
            if (request.method == "POST" and request.url.path.endswith("/delivery-notes")
                    and request.headers.get("X-Ithute-Synthetic-Lost-Reply") == "1"):
                assert response.status_code == 200
                lost.append(response.status_code)
                return JSONResponse({"detail":"Synthetic lost reply"}, 503, headers={"Cache-Control":"no-store"})
            return response
        origin = stack.enter_context(_loopback(app))
        native = fixture.rotate_native(origin)
        tokens = [native[t] for t in tokens]
        inactive = native[inactive]
        secondary = fixture.secondary_sessions()
        unavailable[0] = True
        assert historical_reads(origin, current, tokens) == prior
        assert worker_calls == [False]*4
        path = root(0)+"/delivery-notes"
        with Client(base_url=origin, trust_env=False, timeout=10) as anon:
            for token in (None, obsolete, foreign):
                checked(anon.get(path, headers=headers(token) if token else {}), 401)
            checked(anon.get(path, headers=headers(inactive)), 403)
        with _loopback(make_app(login, current, tenants, licensed=False)) as expired:
            with Client(base_url=expired, trust_env=False, headers=headers(tokens[0])) as denied:
                checked(denied.get(path), 403)
        # A failed priced operation and a late activity insert failure must
        # preserve all encrypted records, counters and historical receipts.
        with Client(base_url=origin, trust_env=False, timeout=10, headers=headers(tokens[0])) as writer:
            checked(writer.post(root(0)+"/documents", json={
                "data":history[0]["quote"][1].model_dump(mode="json")}), 503)
            assert worker_calls == [False]*4+[True]
            assert snapshot(restored) == before
            ids = checked(writer.get(path))
            body = dict(ids, company="Synthetic", party="Failure fixture", detail="Rollback",
                        issued="2026-12-30", items=[dict(description="Parcel", quantity=2)])
            with restored.begin() as db:
                db.exec_driver_sql(f"ALTER TABLE {PRODUCT}.imail_activity ADD CONSTRAINT "
                    f"synthetic_workload_rollback CHECK(mailbox_id <> '{owners[0]}') NOT VALID")
            try:
                assert checked(writer.post(path, json=body), 503) == {
                    "detail":"Delivery save unconfirmed. Check the stored reference"}
                checked(writer.get(path+"/receipt", params={"request_id":ids["request_id"]}), 404)
                assert snapshot(restored) == before
            finally:
                with restored.begin() as db:
                    db.exec_driver_sql(f"ALTER TABLE {PRODUCT}.imail_activity DROP CONSTRAINT synthetic_workload_rollback")
        def retire():
            events = fixture.retire()
            foreign_login.logout(foreign)
            assert foreign_login.resolve(foreign) is None
            assert snapshot(source) == before and worker_calls == [False]*4+[True]
            return events
        # The existing source workload retains all original delivery checks.
        # Here it uses independently restored, genuinely signed-in native
        # actors and distinct same-owner sessions rather than direct tokens.
        reviewed_delivery(restored, origin, tenants, rows, login,
            [(None, None)]*4, cipher, lost, secured=secured, reverse=reverse,
            restored_sessions=(tokens, [secondary[t] for t in tokens[:2]],
                               fixture.retire_secondary_sessions, retire),
            retained_archives=archives, report_context=dict(complete_auth_restore=True,
                native_http_actor_count=len(fixture.actors), second_native_session_per_actor=True,
                incomplete_archives_rejected=True, restricted_restored_roles=True,
                source_unchanged=True, historical_archive_rows=archives, external_actions=0,
                synthetic_provider_outage_rollback=True))


if __name__ == "__main__":
    for mode in (False, True):
        for order in (False, True):
            exercise(secured=mode, reverse=order)
