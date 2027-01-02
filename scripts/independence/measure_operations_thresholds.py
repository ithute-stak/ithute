"""Bounded signed-in threshold comparisons on synthetic server and audit histories."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from secrets import token_urlsafe
from threading import Barrier
from time import perf_counter, time
from uuid import uuid4

from httpx import Client
from sqlalchemy.orm import sessionmaker

from ithute_operations import create_app, storage
from ithute_operations.service import Operations, Policy
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize

from .measure import summarize
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, elapsed, snapshot
from .reviewed_workload import (
    ROUNDS, additions, evidence, measure_batches, reader_indices, unchanged_except,
)

PRODUCT = "operations"
ROOT = "/api/v1/" + PRODUCT


def reviewed_thresholds(data, origin, tenants, rows, login, *, secured, reverse):
    """Finish the real reviewed edit/receipt/replay while other lanes read."""
    before = snapshot(data)
    with ExitStack() as stack:
        clients, tokens, people = [], [], []
        for lane in range(4):
            tenant = str(tenants[lane % 2])
            actor, name, password = str(uuid4()), f"mixed{lane}", token_urlsafe(24)
            rights = ["operations.read", "operations.manage"] if lane < 2 else ["operations.read"]
            login.provision(tenant, actor, name, rights, password=password)
            token = login.local(tenant, name, password)["token"]
            people.append(actor)
            tokens.append(token)
            clients.append(stack.enter_context(Client(
                base_url=origin, trust_env=False, follow_redirects=False,
                headers={"Authorization": "Bearer " + token}, timeout=15,
            )))

        def url(row):
            return f"{ROOT}/tenants/{row['tenant_id']}/thresholds"

        def query(client, row):
            response = client.get(url(row), params={"hostname": row["hostname"]})
            assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
            return response.json()

        def change(row):
            new_limits = dict(row["limits"], offline_alert_minutes=row["limits"]["offline_alert_minutes"] + 1)
            return (
                dict(server_id=row["server_id"], hostname=row["hostname"],
                     revision=row["revision"], previous=row["limits"], limits=new_limits),
                dict(row, revision=row["revision"] + 1, limits=new_limits),
            )

        # All account/role checks run before mutable work, with intact table
        # snapshots; tenants deliberately share hostnames but not identities.
        for t in range(2):
            own, other = rows[t][0], rows[1 - t][0]
            assert query(clients[t], own) == own
            payload, _ = change(own)
            assert clients[t + 2].post(url(own), json=payload).status_code == 403
            assert clients[t].post(url(other), json=payload).status_code == 403
            assert clients[t].get(url(other), params={"hostname": other["hostname"]}).status_code == 403
        assert before == snapshot(data)

        def write(t, index):
            original = rows[t][index]
            client = clients[t]
            payload, proposed = change(original)
            start = perf_counter()
            assert query(client, original) == original
            saved = client.post(url(original), json=payload)
            assert saved.status_code == 200 and saved.json() == proposed
            assert query(client, original) == proposed
            duration = elapsed(start)
            # Replay must not increment revision or allocate another audit.
            assert client.post(url(original), json=payload).status_code == 409
            return duration

        def read(t, index):
            samples = []
            for n in reader_indices(index, t, len(rows[t])):
                original = rows[t][n]
                start = perf_counter()
                assert query(clients[t + 2], original) == original
                samples.append(elapsed(start))
            return samples

        writes, reads = measure_batches(write, read, reverse=reverse)
        for t in range(2):
            for n in (*range(ROUNDS), len(rows[t]) - 1):
                row = rows[t][n]
                expected = change(row)[1] if n < ROUNDS else row
                assert query(clients[t + 2], row) == expected
        for lane, token in enumerate(tokens):
            assert clients[lane].post(ROOT + "/auth/logout").status_code == 200
            assert login.resolve(token) is None
            row = rows[lane % 2][0]
            assert clients[lane].get(url(row), params={"hostname": row["hostname"]}).status_code == 401

    # Compare every stored column; do not infer correctness from the request
    # sample or from aggregate counts. Old audit rows must remain identical.
    after = snapshot(data)
    server_key, audit_key = ("operations", "servers"), ("operations", "audit")
    assert before.keys() == after.keys()
    changed = {
        row["server_id"]: (change(row)[1]["limits"], people[t])
        for t in range(2) for row in rows[t][:ROUNDS]
    }
    expected_rows = {}
    for text in before[server_key]:
        row = json.loads(text)
        if row["id"] in changed:
            row.update(changed[row["id"]][0])
        expected_rows[row["id"]] = row
    actual_rows = {row["id"]: row for row in map(json.loads, after[server_key])}
    assert actual_rows == expected_rows
    assert len(after[server_key]) == len(before[server_key]) == 512
    added = additions(before, after, audit_key, 2 * ROUNDS)
    assert {(e["server_id"], e["actor"], e["reference"], e["action"]) for e in added} == {
        (key, actor, key, "thresholds.update") for key, (_, actor) in changed.items()
    }
    unchanged_except(before, after, {server_key, audit_key})
    report = evidence(writes, reads, reverse=reverse, secured=secured)
    report.update(product=PRODUCT, records=512, tenants=2, audited_writes=len(added),
                  post_workload_records_checked=512, replay_conflicts=2 * ROUNDS)
    print(json.dumps(report), flush=True)
    assert report["within_bounds"], "Reviewed Operations latency or Python RSS exceeded the declared bound"


def run(*, secured=False, reviewed=False, reverse=False, reviewed_only=False):
    if not __debug__:
        raise RuntimeError("Assertions required")
    with disposable() as (fresh, _), ExitStack() as stack:
        data, auth = fresh("threshold_timing_data"), fresh("threshold_timing_auth")
        stack.callback(data.dispose)
        stack.callback(auth.dispose)
        storage.initialize(data)
        initialize(auth, PRODUCT)
        policy = None
        if secured:
            from ithute_shared.security import ProductSecurity, initialize as controls
            controls(auth, PRODUCT)
            policy = ProductSecurity(PRODUCT, auth)
        login = ProductLogin(PRODUCT, auth, security=policy)

        def unavailable(*_args):
            raise AssertionError("Threshold comparisons must not collect observations")

        service = Operations(
            sessionmaker(data), unavailable,
            Policy(backup_max_age_seconds=3600, backup_offsite_max_age_seconds=3600,
                   backup_require_offsite=False, operations_slo_target=0.99),
        )
        app = create_app(verify=login, service=service)
        tenants = [uuid4(), uuid4()]
        ProductLicenses(PRODUCT, {"local": {PRODUCT: ["monitor"]}},
                        [Subscription(str(t), "local", "active", 0, int(time()) + 900) for t in tenants],
                        required={"operations.read": "monitor", "operations.manage": "monitor"}).install(app)

        rows = []
        events = 0
        for lane, tenant in enumerate(tenants):
            servers, history, expected = [], [], []
            actor = uuid4()
            for index in range(256):
                node = uuid4()
                # Identical hostnames, distinct data and version counts.
                hostname = f"fixture-{index}.example.invalid"
                limits = dict(cpu_alert_percent=80 + lane, memory_alert_percent=80 + index % 20,
                              disk_alert_percent=85 + lane, offline_alert_minutes=5 + index + lane)
                version = 2 + (index + lane) % 8
                servers.append(dict(id=node, tenant_id=tenant, name=f"Fixture {index}",
                                    hostname=hostname, region="isolated", roles_json="[]", **limits))
                history.append(dict(server_id=node, actor=actor, action="server.register", reference=node))
                for offset in range(version):
                    history.append(dict(server_id=node, actor=actor, reference=node,
                                        action="server.update" if offset % 2 else "thresholds.update"))
                expected.append(dict(server_id=str(node), tenant_id=str(tenant), hostname=hostname,
                                     revision=version, limits=limits))
            with data.begin() as db:
                db.execute(storage.Account.__table__.insert(), dict(tenant_id=tenant))
                db.execute(storage.Server.__table__.insert(), servers)
                db.execute(storage.Audit.__table__.insert(), history)
            events += len(history)
            rows.append(expected)

        tokens, clients = [], []
        origin = stack.enter_context(_loopback(app))
        for lane in range(4):
            tenant = str(tenants[lane % 2])
            name, password = f"reader{lane}", token_urlsafe(24)
            login.provision(tenant, str(uuid4()), name, ["operations.read"], password=password)
            token = login.local(tenant, name, password)["token"]
            tokens.append(token)
            clients.append(stack.enter_context(Client(
                base_url=origin, trust_env=False, follow_redirects=False,
                headers={"Authorization": "Bearer " + token}, timeout=15,
            )))

        if reviewed_only:
            # The read-only suite remains a separate CI step. These four
            # fresh databases test only the new mixed-workload acceptance.
            for lane, token in enumerate(tokens):
                assert clients[lane].post(ROOT + "/auth/logout").status_code == 200
                assert login.resolve(token) is None
            reviewed_thresholds(data, origin, tenants, rows, login, secured=secured, reverse=reverse)
            return

        before = snapshot(data)

        def endpoint(org):
            return f"{ROOT}/tenants/{org}/thresholds"

        def read(lane, index):
            expected = rows[lane % 2][index]
            start = perf_counter()
            result = clients[lane].get(endpoint(expected["tenant_id"]), params={"hostname": expected["hostname"]})
            duration = elapsed(start)
            assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
            assert result.json() == expected
            return duration

        for lane in range(4):
            own, other = rows[lane % 2][255], rows[(lane + 1) % 2][255]
            assert clients[lane].get(endpoint(other["tenant_id"]), params={"hostname": other["hostname"]}).status_code == 403
            assert clients[lane].get(endpoint(own["tenant_id"]), params={"hostname": "absent.example.invalid"}).status_code == 404
            read(lane, 255)
        serial = [read(0, index) for index in range(100)]
        gate = Barrier(4, timeout=15)

        def batch(lane):
            gate.wait()
            return [read(lane, (lane * 17 + index * 53) % 256) for index in range(100)]

        with ThreadPoolExecutor(max_workers=4) as pool:
            samples = [value for group in pool.map(batch, range(4)) for value in group]
        assert len(samples) == 400
        for lane, token in enumerate(tokens):
            assert clients[lane].post(ROOT + "/auth/logout").status_code == 200
            assert login.resolve(token) is None
            expected = rows[lane % 2][255]
            assert clients[lane].get(endpoint(expected["tenant_id"]), params={"hostname": expected["hostname"]}).status_code == 401
        assert before == snapshot(data)
        print(json.dumps(dict(servers=512, audit_events=events, tenants=2, clients=4, security=secured,
                              serial=summarize(serial), parallel=summarize(samples),
                              over_two_seconds=sum(value > 2000 for value in serial + samples))))
        if reviewed:
            reviewed_thresholds(data, origin, tenants, rows, login, secured=secured, reverse=reverse)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--security", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--reviewed", action="store_true", help="Standard read suite and mixed reviewed workload")
    mode.add_argument("--reviewed-only", action="store_true", help="Mixed reviewed workload only; run the standard read suite separately")
    parser.add_argument("--reverse", action="store_true", help="Reverse the mixed workload's record order")
    args = parser.parse_args()
    if args.reverse and not (args.reviewed or args.reviewed_only):
        parser.error("--reverse requires a mixed workload")
    run(secured=args.security, reviewed=args.reviewed or args.reviewed_only,
        reverse=args.reverse, reviewed_only=args.reviewed_only)
