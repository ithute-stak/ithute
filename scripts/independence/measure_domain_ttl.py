"""Measure exact unpublished draft metadata reads in a bounded disposable store."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from secrets import token_urlsafe
from threading import Barrier
from time import perf_counter
from uuid import uuid4

from httpx import Client
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from ithute_domains.storage import Domain, Record
from ithute_shared.login import ProductLogin, initialize

from .measure import summarize
from .measure_tenant_sessions import _loopback
from .measure_workflows import fixture
from .rehearse import disposable, elapsed, snapshot


def run(*, secured=False):
    if not __debug__:
        raise RuntimeError("Assertions required")
    product, root = "domains", "/api/v1/domains"
    with disposable() as (fresh, _):
        data = fresh("domain_ttl_data")
        auth = fresh("domain_ttl_auth")
        try:
            tenants = (uuid4(), uuid4())
            create, _, options, permissions = fixture(product, data, *tenants, uuid4())
            # Retain the 25 original fixture records per tenant and add 487 more.
            ids = {}
            with sessionmaker(data).begin() as db:
                for tenant in tenants:
                    row = db.scalars(select(Domain).where(Domain.tenant_id == tenant)).one()
                    ids[tenant] = str(row.id)
                    row.zone_revision = 512
                    db.add_all([
                        Record(domain_id=row.id, name=f"www{index:02d}.{row.ascii_name}",
                               rtype="A", ttl=300, contents=["192.0.2.1"])
                        for index in range(25, 512)
                    ])
            before = snapshot(data)
            initialize(auth, product)
            policy = None
            if secured:
                from ithute_shared.security import ProductSecurity, initialize as controls
                controls(auth, product)
                policy = ProductSecurity(product, auth)
            login = ProductLogin(product, auth, security=policy)
            with ExitStack() as stack:
                origin = stack.enter_context(_loopback(create(verify=login, **options)))
                clients, tokens = [], []
                for lane in range(4):
                    tenant = tenants[lane % 2]
                    subject, password = str(uuid4()), token_urlsafe(24)
                    username = f"viewer{lane}"
                    login.provision(str(tenant), subject, username, permissions, password=password)
                    client = stack.enter_context(Client(
                        base_url=origin, timeout=15, trust_env=False, follow_redirects=False,
                    ))
                    signed = client.post(root + "/auth/login", json={
                        "tenant": str(tenant), "username": username, "password": password,
                    })
                    assert signed.status_code == 200
                    token = signed.json()["token"]
                    client.headers["Authorization"] = "Bearer " + token
                    clients.append(client)
                    tokens.append(token)

                def params(tenant, index):
                    return dict(domain_id=ids[tenant], name=f"www{index:02d}.{tenant}.invalid",
                                type="A")

                def endpoint(tenant):
                    return f"{root}/tenants/{tenant}/draft-ttl/status"

                def read(lane, index):
                    tenant = tenants[lane % 2]
                    key = params(tenant, index)
                    started = perf_counter()
                    response = clients[lane].get(endpoint(tenant), params=key)
                    duration = elapsed(started)
                    assert response.status_code == 200
                    assert "no-store" in response.headers["cache-control"]
                    assert response.json() == {
                        **key, "domain": f"{tenant}.invalid", "ttl": 300,
                        "revision": 512, "published": False,
                    }
                    return duration

                for lane in range(4):
                    own, foreign = tenants[lane % 2], tenants[1 - lane % 2]
                    read(lane, 511)
                    assert clients[lane].get(endpoint(own), params=params(foreign, 511)).status_code == 404
                    assert clients[lane].get(endpoint(foreign), params=params(foreign, 511)).status_code == 403
                serial = [read(0, 511 - index) for index in range(100)]
                gate = Barrier(4, timeout=15)

                def batch(lane):
                    gate.wait()
                    return [read(lane, (lane * 17 + index * 53) % 512) for index in range(100)]

                with ThreadPoolExecutor(max_workers=4) as pool:
                    samples = [value for group in pool.map(batch, range(4)) for value in group]
                assert len(samples) == 400
                for lane, (client, token) in enumerate(zip(clients, tokens, strict=True)):
                    tenant = tenants[lane % 2]
                    assert client.post(root + "/auth/logout").status_code == 200
                    assert login.resolve(token) is None
                    assert client.get(endpoint(tenant), params=params(tenant, 511)).status_code == 401
            assert snapshot(data) == before
            print(json.dumps({
                "records": 1024, "tenants": 2, "clients": 4, "security": secured,
                "serial": summarize(serial), "parallel": summarize(samples),
                "over_two_seconds": sum(value > 2000 for value in serial + samples),
            }))
        finally:
            data.dispose()
            auth.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--security", action="store_true")
    run(secured=parser.parse_args().security)
