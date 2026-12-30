"""Synthetic overlap test for same-name accounts. No supplied database or network."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from pathlib import Path
from random import Random
import secrets
from threading import Barrier
from time import perf_counter
import tomllib

from fastapi import FastAPI
from fastapi.testclient import TestClient
from ithute_shared.login import ProductLogin, initialize
from .measure import summarize
from .rehearse import disposable, elapsed


def exercise(product, engine):
    initialize(engine, product)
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
            for _ in range(3):
                pair = list(workers.map(sign_in, range(2)))
                for lane, (token, duration) in enumerate(pair):
                    read(lane, token, tenants[lane], 200)
                    read(lane, token, tenants[1 - lane], 403)
                    timings.append(duration)
                pairs.append(pair)
        assert len({token for pair in pairs for token, _ in pair}) == 6
        # Revoking one tenant must not affect the same username and subject in the other.
        login.change(tenants[0], "viewer", active=False)
        for pair in pairs:
            read(0, pair[0][0], tenants[0], 401)
            read(1, pair[1][0], tenants[1], 200)
        for pair in pairs:
            login.logout(pair[1][0])
            read(1, pair[1][0], tenants[1], 401)
        return dict(
            product=product,
            login=summarize(timings),
            over_two_seconds=sum(value > 2000 for value in timings),
        )


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    catalog = Path(__file__).resolve().parents[2] / "products/catalog.toml"
    products = sorted(tomllib.loads(catalog.read_text())["products"])
    assert len(products) == 14
    # Fixed shuffled order for reproduction. Never seed credentials from this generator.
    Random(609).shuffle(products)
    with disposable() as (fresh, _):
        for product in products:
            engine = fresh("overlap_" + product)
            try:
                print(json.dumps(exercise(product, engine)), flush=True)
            finally:
                engine.dispose()


if __name__ == "__main__":
    run()
