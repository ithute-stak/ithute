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

PRODUCT = "operations"
ROOT = "/api/v1/" + PRODUCT


def run(*, secured=False):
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
                        required={"operations.read": "monitor"}).install(app)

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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--security", action="store_true")
    run(secured=parser.parse_args().security)
