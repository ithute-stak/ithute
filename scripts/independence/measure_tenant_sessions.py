"""Synthetic overlap test for same-name accounts. Disposable stores and optional loopback HTTP only."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
import json
from pathlib import Path
from random import Random
import secrets
from threading import Barrier
from time import perf_counter
import tomllib

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from ithute_shared.login import ProductLogin, initialize
from ithute_shared.login.storage import accounts
from .measure import summarize
from .rehearse import disposable, elapsed


def _backlog(engine):
    """Give a separate disabled tenant expired rows without creating credentials."""
    with engine.begin() as db:
        db.execute(
            accounts.insert().values(
                id="synthetic",
                tenant="prior",
                subject="disabled",
                username="disabled",
                permissions=[],
                active=False,
            )
        )
        db.execute(
            text("""INSERT INTO product_login.sessions(fingerprint,account,expires)
            SELECT 'expired-'||n, 'synthetic', 1 FROM generate_series(1,8192) AS n""")
        )
        db.execute(text("ANALYZE product_login.sessions"))


def _check_backlog(engine, sign_ins, live):
    with engine.connect() as db:
        expired, total = db.execute(text("""SELECT
            count(*) FILTER (WHERE expires=1 AND account='synthetic'), count(*)
            FROM product_login.sessions""")).one()
        assert expired == max(0, 8192 - sign_ins * 128)
        assert total == expired + live
        return expired


@contextmanager
def _loopback(app):
    """Serve a single synthetic application on an ephemeral IPv4 loopback port."""
    import socket
    from threading import Thread
    from time import sleep

    import uvicorn

    # Bind first so another local process cannot claim the port before startup.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            access_log=False,
            log_config=None,
            proxy_headers=False,
            server_header=False,
            ws="none",
            timeout_graceful_shutdown=5,
        )
        server = uvicorn.Server(config)
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            deadline = perf_counter() + 10
            while not server.started:
                if not worker.is_alive() or perf_counter() >= deadline:
                    raise RuntimeError("Disposable HTTP server unavailable")
                sleep(0.01)
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            worker.join(timeout=10)
            if worker.is_alive():
                raise RuntimeError("Disposable HTTP server did not stop")


def exercise(product, engine, *, backlog=False, sustained=False, loopback=False):
    rounds = 50 if sustained else 3
    initialize(engine, product)
    if backlog:
        _backlog(engine)
        _check_backlog(engine, 0, 0)
    login = ProductLogin(product, engine)
    app = FastAPI()
    login.install(app, product)
    root = "/api/v1/" + product
    tenants = ("fixture-a", "fixture-b")
    username = "shared@example.invalid"
    passwords = [secrets.token_urlsafe(24) for _ in tenants]
    for tenant, password in zip(tenants, passwords, strict=True):
        login.provision(
            tenant, "viewer", username, [product + ".read"], password=password
        )

    gate = Barrier(2, timeout=15)
    with ExitStack() as stack:
        if loopback:
            from httpx import Client

            url = stack.enter_context(_loopback(app))
            clients = [
                stack.enter_context(
                    Client(
                        base_url=url,
                        trust_env=False,
                        follow_redirects=False,
                        timeout=15,
                    )
                )
                for _ in tenants
            ]
        else:
            clients = [stack.enter_context(TestClient(app)) for _ in tenants]

        def sign_in(lane):
            payload = dict(
                username=username, password=passwords[lane], tenant=tenants[lane]
            )
            gate.wait()
            start = perf_counter()
            response = clients[lane].post(root + "/auth/login", json=payload)
            duration = elapsed(start)
            assert (
                response.status_code == 200
                and "no-store" in response.headers["cache-control"]
            )
            return response.json()["token"], duration

        def read(lane, token, tenant, status):
            response = clients[lane].get(
                root + "/tenants/" + tenant + "/account",
                headers={"Authorization": "Bearer " + token},
            )
            assert response.status_code == status
            if status == 200:
                assert "no-store" in response.headers["cache-control"]
                account = response.json()
                assert account["tenant"] == tenant and account["subject"] == "viewer"
                assert account["method"] == "password" and account["product"] == product

        pairs = []
        timings = []
        with ThreadPoolExecutor(max_workers=2) as workers:
            for _ in range(rounds):
                pair = list(workers.map(sign_in, range(2)))
                for lane, (token, duration) in enumerate(pair):
                    read(lane, token, tenants[lane], 200)
                    read(lane, token, tenants[1 - lane], 403)
                    timings.append(duration)
                pairs.append(pair)
                if backlog:
                    _check_backlog(engine, len(timings), len(timings))
        assert len({token for pair in pairs for token, _ in pair}) == 2 * rounds
        # Revoking one tenant must not affect the same username and subject in the other.
        login.change(tenants[0], "viewer", active=False)
        for pair in pairs:
            read(0, pair[0][0], tenants[0], 401)
            read(1, pair[1][0], tenants[1], 200)
        for pair in pairs:
            login.logout(pair[1][0])
            read(1, pair[1][0], tenants[1], 401)
        result = dict(
            product=product,
            login=summarize(timings),
            over_two_seconds=sum(value > 2000 for value in timings),
        )
        if loopback:
            result["transport"] = "loopback"
        if sustained and backlog:
            # Pairs 1-32 drain 8,192 expired rows in batches of 128 per login.
            # Keep the drain and subsequent steady sample separately observable.
            result["draining"] = summarize(timings[:64])
            result["drained"] = summarize(timings[64:])
        if backlog:
            result["remaining"] = _check_backlog(engine, len(timings), 0)
        return result


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--backlog",
        action="store_true",
        help="Check cleanup with 8,192 expired synthetic sessions per product",
    )
    parser.add_argument(
        "--sustained",
        action="store_true",
        help="Run 50 paired sign-ins per product, checking isolation and revocation for all 100 sessions",
    )
    parser.add_argument(
        "--reverse", action="store_true", help="Reverse the seeded product order"
    )
    parser.add_argument(
        "--loopback",
        action="store_true",
        help="Use a temporary local HTTP server per product with proxies and redirects off",
    )
    options = parser.parse_args()
    catalog = Path(__file__).resolve().parents[2] / "products/catalog.toml"
    products = sorted(tomllib.loads(catalog.read_text())["products"])
    assert len(products) == 14
    # Fixed shuffled order for reproduction. Never seed credentials from this generator.
    Random(609).shuffle(products)
    if options.reverse:
        products.reverse()
    with disposable() as (fresh, _):
        for product in products:
            engine = fresh("overlap_" + product)
            try:
                print(
                    json.dumps(
                        exercise(
                            product,
                            engine,
                            backlog=options.backlog,
                            sustained=options.sustained,
                            loopback=options.loopback,
                        )
                    ),
                    flush=True,
                )
            finally:
                engine.dispose()


if __name__ == "__main__":
    run()
