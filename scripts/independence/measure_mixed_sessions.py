"""Paired tenant logins with concurrent authenticated business reads on loopback."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from secrets import token_urlsafe
from threading import Barrier
from time import perf_counter
from uuid import uuid4

from httpx import Client
from ithute_shared.login import ProductLogin, initialize

from .measure import summarize
from .measure_tenant_sessions import _backlog, _check_backlog, _loopback
from .measure_workflows import fixture
from .rehearse import disposable, elapsed

PRODUCTS = ("hosting", "domains", "hardware", "mail_operations")


def verify(product, tenant, lane, result):
    """Check both tenants against their own fixture. A 200 alone is insufficient."""
    if product == "hosting":
        count = (24, 8)[lane]
        assert result["hosting_database_count"] == count
        assert result["hosting_database_storage_bytes"] == count * 256 * 1024**2
    elif product == "domains":
        domain = f"{tenant}.invalid"
        assert not result["more"] and len(result["items"]) == 25
        for index, row in enumerate(result["items"]):
            assert row["name"] == f"www{index:02d}.{domain}"
            assert row["domain"] == domain and row["revision"] == 25
            assert row["ttl"] == 300 and "contents" not in row
    elif product == "hardware":
        assert len(result) == 25
        assert {row["name"] for row in result} == {str(tenant)}
        assert {row["tag"] for row in result} == {f"TEST-{n:02d}" for n in range(25)}
    elif product == "mail_operations":
        assert result == {
            "snapshot_id": str(tenant),
            "deferred": [f"{n:05X}" for n in range((25, 2)[lane])],
        }
    else:
        raise ValueError("Unsupported mixed workload")


def verify_devices(engine, tenants, subject, readers, rounds):
    from sqlalchemy import select
    from ithute_shared.login import fingerprint
    from ithute_shared.login.storage import accounts
    from ithute_shared.security.storage import devices, events

    with engine.connect() as db:
        rows = db.execute(
            select(
                accounts.c.tenant, accounts.c.subject, devices.c.fingerprint
            ).select_from(
                devices.outerjoin(accounts, accounts.c.id == devices.c.account)
            )
        ).all()
        assert len(rows) == len(readers)
        assert set(rows) == {
            (str(tenant), subject, fingerprint(token))
            for tenant, token in zip(tenants, readers)
        }
        if readers:
            return
        records = db.execute(
            select(
                events.c.tenant, events.c.actor, events.c.action, events.c.reference
            ).where(events.c.action.in_(["login.password", "session.logout"]))
        ).all()
        assert len(records) == 4 * rounds + 3
        assert all(row.actor == subject for row in records)
        for lane, tenant in enumerate(tenants):
            actions = [r.action for r in records if r.tenant == str(tenant)]
            assert actions.count("login.password") == rounds + 1
            assert actions.count("session.logout") == rounds + lane
        refs = [r.reference for r in records if r.action == "login.password"]
        assert all(refs) and len(set(refs)) == 2 * (rounds + 1)


def exercise(product, engine, *, secured=False):
    if product not in PRODUCTS:
        raise ValueError("Unexpected product")
    initialize(engine, product)
    policy = None
    if secured:
        from ithute_shared.security import ProductSecurity, initialize as controls

        controls(engine, product)
        policy = ProductSecurity(product, engine)
    login = ProductLogin(product, engine, security=policy)
    tenants = (uuid4(), uuid4())
    subject = str(uuid4())
    create, resource, options, permissions = fixture(product, engine, *tenants, subject)
    app = create(verify=login, **options)
    name = "local@example.invalid"
    secrets = [token_urlsafe(24) for _ in tenants]
    for tenant, password in zip(tenants, secrets, strict=True):
        login.provision(str(tenant), subject, name, permissions, password=password)

    root = "/api/v1/" + product
    with ExitStack() as stack:
        origin = stack.enter_context(_loopback(app))
        clients = [
            stack.enter_context(
                Client(
                    base_url=origin, timeout=15, trust_env=False, follow_redirects=False
                )
            )
            for _ in range(4)
        ]

        def sign_in(lane):
            fields = dict(
                tenant=str(tenants[lane]), username=name, password=secrets[lane]
            )
            start = perf_counter()
            response = clients[lane].post(root + "/auth/login", json=fields)
            duration = elapsed(start)
            assert response.status_code == 200
            assert "no-store" in response.headers["cache-control"]
            return response.json()["token"], duration

        def read(lane, token, *, foreign=False, expected=200):
            tenant = tenants[1 - lane if foreign else lane]
            url = f"{root}/tenants/{tenant}/{resource}"
            headers = {"Authorization": "Bearer " + token}
            start = perf_counter()
            response = clients[lane + 2].get(url, headers=headers)
            duration = elapsed(start)
            assert response.status_code == expected
            if expected == 200:
                assert "no-store" in response.headers["cache-control"]
                verify(product, tenant, lane, response.json())
            return duration

        def sign_out(lane, token):
            response = clients[lane].post(
                root + "/auth/logout", headers={"Authorization": "Bearer " + token}
            )
            assert response.status_code == 200
            read(lane, token, expected=401)

        readers = [sign_in(lane)[0] for lane in range(2)]
        for lane, token in enumerate(readers):
            read(lane, token)
            read(lane, token, foreign=True, expected=403)
        _backlog(engine)
        _check_backlog(engine, 0, 2)
        barrier = Barrier(4, timeout=15)

        def task(index):
            barrier.wait()
            if index < 2:
                return sign_in(index)
            lane = index - 2
            return [read(lane, readers[lane]) for _ in range(8)]

        logins, reads = [], []
        seen = set(readers)
        with ThreadPoolExecutor(max_workers=4) as pool:
            for step in range(50):
                first, second, left, right = pool.map(task, range(4))
                reads.extend(left + right)
                for lane, (token, duration) in enumerate((first, second)):
                    assert token not in seen
                    seen.add(token)
                    read(lane, token)
                    read(lane, token, foreign=True, expected=403)
                    sign_out(lane, token)
                    logins.append(duration)
                _check_backlog(engine, len(logins), 2)
                if secured:
                    verify_devices(engine, tenants, subject, readers, step + 1)

        login.change(str(tenants[0]), subject, active=False)
        read(0, readers[0], expected=401)
        read(1, readers[1])
        sign_out(1, readers[1])
        assert _check_backlog(engine, len(logins), 0) == 0
        if secured:
            verify_devices(engine, tenants, subject, [], 50)
        assert len(seen) == 102 and len(logins) == 100 and len(reads) == 800
        return dict(
            product=product,
            security=secured,
            resource=resource,
            login=summarize(logins),
            reads=summarize(reads),
            login_over_two_seconds=sum(t > 2000 for t in logins),
            read_over_two_seconds=sum(t > 2000 for t in reads),
            draining=summarize(logins[:64]),
            drained=summarize(logins[64:]),
        )


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--reverse", action="store_true", help="Reverse the product order"
    )
    parser.add_argument(
        "--security",
        action="store_true",
        help="Verify local devices and audit history without enrolling factors",
    )
    args = parser.parse_args()
    with disposable() as (fresh, _):
        for product in reversed(PRODUCTS) if args.reverse else PRODUCTS:
            engine = fresh("mixed_" + product)
            try:
                print(
                    json.dumps(exercise(product, engine, secured=args.security)),
                    flush=True,
                )
            finally:
                engine.dispose()


if __name__ == "__main__":
    run()
