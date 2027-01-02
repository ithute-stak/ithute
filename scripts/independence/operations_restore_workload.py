"""Actual bounded, installed Operations threshold workflow on disposable restores.

No provider, remote agent, command execution, operator credentials or live
configuration is involved. Reuse the independently recovered authority and
restricted server store from the product's complete composite rehearsal.
"""
from contextlib import ExitStack
import json
from secrets import token_urlsafe
from time import perf_counter
from uuid import uuid4

from fastapi.responses import JSONResponse
from httpx import Client

from ithute_operations import storage
from ithute_shared.login import ProductLogin, initialize

from .composite_fixture_login import CompositeFixtureLogin
from .measure_tenant_sessions import _loopback
from .operations_composite_restore import (PRODUCT, PREFIX, TABLES, app_for,
                                           checked, header, restricted, seed)
from .operations_workload_delta import reconcile
from .rehearse import disposable, snapshot
from .reviewed_workload import ROUNDS, evidence, measure_batches, reader_indices
from .workload_archive import rehearse_partial

SIZE = 512
ROOT = "/api/v1/operations"


def seed_thresholds(source, tenants, actors):
    """Keep complete earlier composite history; add 512 records per tenant."""
    rows = []
    with source.begin() as db:
        for lane, tenant in enumerate(tenants):
            servers, audit, expected = [], [], []
            for index in range(SIZE):
                key = uuid4()
                hostname = f"workload-{index}.example.invalid"
                limits = dict(cpu_alert_percent=80 + lane,
                              memory_alert_percent=80 + index % 20,
                              disk_alert_percent=85 + lane,
                              offline_alert_minutes=5 + index + lane)
                revision = 2 + (index + lane) % 8
                servers.append(dict(id=key, tenant_id=tenant, name=f"Fixture {index}",
                                    hostname=hostname, region="isolated",
                                    roles_json="[]", **limits))
                audit.append(dict(server_id=key, actor=actors[lane],
                                  action="server.register", reference=key))
                for offset in range(revision):
                    audit.append(dict(server_id=key, actor=actors[lane],
                        action="server.update" if offset % 2 else "thresholds.update",
                        reference=key))
                expected.append(dict(server_id=str(key), tenant_id=str(tenant),
                                     hostname=hostname, limits=limits, revision=revision))
            db.execute(storage.Server.__table__.insert(), servers)
            db.execute(storage.Audit.__table__.insert(), audit)
            rows.append(expected)
    return rows


def exercise(*, secured, reverse):
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored, auth, cross = [
            fresh(PREFIX + "_" + suffix) for suffix in ("source", "restore", "auth", "cross")]
        for engine in (source, restored, auth, cross):
            stack.callback(engine.dispose)
        tenants, writers, reviewers = [[uuid4(), uuid4()] for _ in range(3)]
        fixture = CompositeFixtureLogin(PRODUCT, auth, secured=secured)
        rights = ["operations.read", "operations.manage", "operations.review"]
        writer_tokens, reader_tokens = [], []
        for lane, tenant in enumerate(tenants):
            if secured:
                fixture.provision_and_sign_in(tenant, uuid4(), "policy-maker", ["guard.request"])
                fixture.provision_and_sign_in(tenant, uuid4(), "policy-approver", ["guard.review"])
            writer_tokens.append(fixture.provision_and_sign_in(tenant, writers[lane], "writer", rights))
            reader_tokens.append(fixture.provision_and_sign_in(tenant, reviewers[lane], "reviewer", rights))
        limited = fixture.provision_and_sign_in(tenants[0], uuid4(), "reader", ["operations.read"])
        initialize(cross, "hardware")
        other = ProductLogin("hardware", cross)
        secret = token_urlsafe(24)
        other.provision(str(tenants[0]), str(writers[0]), "foreign", rights, password=secret)
        foreign = other.local(str(tenants[0]), "foreign", secret)["token"]
        stack.callback(lambda: other.logout(foreign) if other.resolve(foreign) is not None else None)

        calls, lost = [], []
        historical = seed(source, tenants, writers)
        def root(lane):
            return f"{ROOT}/tenants/{tenants[lane]}"

        def read_history(owner, observer, lane, receipt):
            row = historical[lane]
            server = root(lane) + "/servers/" + row["server"]
            # Registration recovery is deliberately bound to the original
            # actor even when the observer has the same management rights.
            registration = root(lane) + "/inventory-registration"
            params = {"request_id": row["prior"]["request_id"]}
            assert checked(owner.get(registration, params=params)) == receipt
            checked(observer.get(registration, params=params), 404)
            assert checked(observer.get(server+"/history")) == row["samples"]
            reviews = checked(observer.get(server+"/reviews"))
            assert len(reviews) == 1 and reviews[0]["request_id"] == row["review"]
            assert reviews[0]["kind"] == "agent.ping" and reviews[0]["payload"] == {}
            assert reviews[0]["actor"] == str(writers[lane])
            incident = checked(observer.get(server+"/incidents/"+row["resolved"]+"/status"))
            assert incident["status"] == "resolved" and incident["revision"] == 2
            return reviews, incident

        # Retain actual local disabled inventory and pending review records in
        # the full source snapshot, not only the measured threshold table.
        receipts, histories = [], []
        with _loopback(app_for(fixture.login, source, tenants, calls)) as origin:
            for lane, row in enumerate(historical):
                with Client(base_url=origin, headers=header(writer_tokens[lane]),
                            trust_env=False, timeout=10) as client:
                    receipt = checked(client.post(root(lane)+"/inventory-registration",json=row["prior"]))
                    assert receipt == dict(row["prior"], tenant_id=str(tenants[lane]),
                        server_id=row["prior"]["request_id"], status="disabled", audit_id=receipt["audit_id"])
                    response = checked(client.put(root(lane)+"/servers/"+row["server"]+
                        "/reviews/"+row["review"],json={"kind":"agent.ping","payload":{}}),202)
                    assert response == {"status":"pending","executed":False}
                    receipts.append(receipt)
                    with Client(base_url=origin, headers=header(reader_tokens[lane]),
                                trust_env=False, timeout=10) as observer:
                        histories.append(read_history(client, observer, lane, receipt))

        rows = seed_thresholds(source, tenants, writers)
        before = snapshot(source)
        assert set(before) == {(PRODUCT, table) for table in TABLES} and all(before.values())
        assert len(before[PRODUCT, "servers"]) == 2 * SIZE + 4
        partial = rehearse_partial(fresh, pg, source, PREFIX, PRODUCT, "audit", before)
        pg("pg_dump", "-Fc", "--schema=" + PRODUCT, "-f", "operations-workload.dump", PREFIX + "_source")
        pg("pg_restore", "-e", "-1", "-d", PREFIX + "_restore", "operations-workload.dump")
        assert snapshot(restored) == before
        old = writer_tokens[0]
        login, renewed, auth_dbs = fixture.recover(fresh, pg, stack, service_partial=partial)
        writer_tokens = [renewed[t] for t in writer_tokens]
        reader_tokens = [renewed[t] for t in reader_tokens]
        limited = renewed[limited]
        runtime = stack.enter_context(restricted(restored, (PREFIX + "_source", PREFIX + "_auth",
                                             PREFIX + "_cross", partial, *auth_dbs)))
        app = app_for(login, runtime, tenants, calls)

        @app.middleware("http")
        async def unavailable(request, call_next):
            response = await call_next(request)
            if (request.method == "POST" and request.url.path.endswith("/thresholds")
                    and request.headers.get("X-Synthetic-Lost") == "1"):
                assert response.status_code == 200
                lost.append(response.status_code)
                return JSONResponse({"detail": "Synthetic committed response unavailable"}, 503,
                                    headers={"Cache-Control": "no-store"})
            return response

        origin = stack.enter_context(_loopback(app))
        native = fixture.rotate_native(origin)
        writer_tokens = [native[t] for t in writer_tokens]
        reader_tokens = [native[t] for t in reader_tokens]
        limited = native[limited]

        def client(token=None):
            return stack.enter_context(Client(base_url=origin, trust_env=False,
                follow_redirects=False, timeout=10, headers=header(token) if token else {}))

        makers, observers = [client(t) for t in writer_tokens], [client(t) for t in reader_tokens]
        low, anon, wrong = client(limited), client(), client(foreign)

        def endpoint(lane):
            return root(lane) + "/thresholds"

        def query(http, lane, row, expected=200):
            response = http.get(endpoint(lane), params={"hostname": row["hostname"]})
            assert response.status_code == expected
            if expected == 200:
                assert "no-store" in response.headers["cache-control"]
                return response.json()

        def change(row):
            limits = dict(row["limits"], offline_alert_minutes=row["limits"]["offline_alert_minutes"] + 1)
            return (dict(server_id=row["server_id"], hostname=row["hostname"],
                         revision=row["revision"], previous=row["limits"], limits=limits),
                    dict(row, revision=row["revision"] + 1, limits=limits))

        for lane in range(2):
            assert read_history(makers[lane], observers[lane], lane, receipts[lane]) == histories[lane]
            checked(makers[1-lane].get(root(lane)+"/inventory-registration",
                params={"request_id": historical[lane]["prior"]["request_id"]}), 403)
            row = rows[lane][0]
            assert query(makers[lane], lane, row) == row
            query(anon, lane, row, 401)
            query(wrong, lane, row, 401)
            query(makers[1-lane], lane, row, 403)
            assert makers[1-lane].post(endpoint(lane), json=change(row)[0]).status_code == 403
            assert makers[lane].post(endpoint(lane), json=dict(change(row)[0], revision=-1)).status_code == 422
            assert makers[lane].post(endpoint(lane), json=dict(change(row)[0],
                   server_id=rows[1-lane][0]["server_id"])).status_code == 409
        assert query(low, 0, rows[0][0]) == rows[0][0]
        assert low.post(endpoint(0), json=change(rows[0][0])[0]).status_code == 403
        with Client(base_url=origin, trust_env=False, headers=header(old)) as retired:
            query(retired, 0, rows[0][0], 401)
        with _loopback(app_for(login, runtime, tenants, calls, licensed=False)) as expired:
            with Client(base_url=expired, trust_env=False, headers=header(writer_tokens[0])) as denied:
                assert denied.get(endpoint(0), params={"hostname": rows[0][0]["hostname"]}).status_code == 403
        assert snapshot(restored) == before

        # Deliberately fail the late audit insert in this disposable target.
        # The existing exact composite recovery remains a separate test.
        first = rows[0][0]
        with restored.begin() as db:
            db.exec_driver_sql("ALTER TABLE operations.audit ADD CONSTRAINT fixture_threshold_rollback "
                f"CHECK(reference <> '{first['server_id']}' OR action <> 'thresholds.update') NOT VALID")
        try:
            # Uvicorn can close a connection after an unhandled database error.
            # Use a dedicated no-retry client, then an independently created
            # connection to verify the unchanged persisted state.
            with Client(base_url=origin, trust_env=False, headers=header(writer_tokens[0])) as failure:
                reply = failure.post(endpoint(0), json=change(first)[0])
                assert reply.status_code == 500
            assert snapshot(restored) == before
        finally:
            with restored.begin() as db:
                db.exec_driver_sql("ALTER TABLE operations.audit DROP CONSTRAINT fixture_threshold_rollback")

        expected = [[], []]
        def write(lane, i):
            row = rows[lane][i]
            payload, proposed = change(row)
            http = makers[lane]
            start = perf_counter()
            assert query(http, lane, row) == row
            reply = http.post(endpoint(lane), json=payload,
                              headers={"X-Synthetic-Lost": "1"})
            assert reply.status_code == 503
            assert reply.json() == {"detail": "Synthetic committed response unavailable"}
            # No retry to resolve uncertainty; read back using another
            # independently authenticated actor's already established session.
            assert query(observers[lane], lane, row) == proposed
            duration = (perf_counter() - start) * 1000
            assert http.post(endpoint(lane), json=payload).status_code == 409
            expected[lane].append(dict(server_id=row["server_id"], tenant_id=row["tenant_id"],
                              previous=row["limits"], limits=proposed["limits"], actor=str(writers[lane])))
            return duration

        def read(lane, i):
            samples = []
            # Independent network client, same observer session, so its
            # concurrent reads cannot reuse the writer's pooled connection.
            with Client(base_url=origin, trust_env=False, timeout=10,
                        headers=header(reader_tokens[lane])) as http:
                for index in reader_indices(i, lane, SIZE):
                    row = rows[lane][index]
                    start = perf_counter()
                    assert query(http, lane, row) == row
                    samples.append((perf_counter() - start) * 1000)
            return samples

        writes, reads = measure_batches(write, read, reverse=reverse)
        after = snapshot(restored)
        assert reconcile(before, after, expected[0] + expected[1]) == 2 * ROUNDS
        assert len(lost) == 2 * ROUNDS and set(lost) == {200}
        assert snapshot(source) == before and not calls
        for lane in range(2):
            assert read_history(makers[lane], observers[lane], lane, receipts[lane]) == histories[lane]
            for i, row in enumerate(rows[lane]):
                target = change(row)[1] if i < ROUNDS else row
                assert query(makers[lane], lane, row) == target
        assert snapshot(restored) == after and not calls
        auth_events = fixture.retire()
        other.logout(foreign)
        assert other.resolve(foreign) is None
        report = evidence(writes, reads, reverse=reverse, secured=secured)
        report.update(product=PRODUCT, seeded_per_tenant=SIZE, historical_servers=2*SIZE+4,
                      ancillary_history_receipts=2,
                      exact_threshold_audits=2*ROUNDS, committed_lost_replies=len(lost),
                      complete_auth_restore=True, incomplete_archives_rejected=True,
                      native_http_actor_count=len(fixture.actors), reconciled_security_events=auth_events,
                      restricted_restored_roles=True, source_unchanged=True, external_actions=0)
        print(json.dumps(report, sort_keys=True), flush=True)
        assert report["within_bounds"], "Operations installed workload exceeded declared bounds"


if __name__ == "__main__":
    for mode in (False, True):
        for order in (False, True):
            exercise(secured=mode, reverse=order)
