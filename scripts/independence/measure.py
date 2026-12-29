"""Bounded in-process local login and account reads. No supplied database or network."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from math import ceil
from pathlib import Path
import secrets
from statistics import median
from time import perf_counter
import tomllib

from fastapi import FastAPI
from fastapi.testclient import TestClient

from ithute_shared.login import ProductLogin, initialize
from .rehearse import disposable, elapsed


def summarize(values):
    return {
        "count": len(values),
        "median_ms": round(median(values), 2),
        "p95_ms": sorted(values)[ceil(0.95 * len(values)) - 1],
        "max_ms": max(values),
    }


def measure(product, engine):
    initialize(engine, product)
    login = ProductLogin(product, engine)
    app = FastAPI()
    login.install(app, product)
    prefix = "/api/v1/" + product
    password = secrets.token_urlsafe(24)
    payload = {
        "username": "viewer@example.invalid",
        "password": password,
        "tenant": "fixture",
    }
    login.provision(
        "fixture", "viewer", payload["username"], [product + ".read"], password=password
    )

    with ExitStack() as stack:
        clients = [stack.enter_context(TestClient(app)) for _ in range(4)]

        def sign_in():
            start = perf_counter()
            response = clients[0].post(prefix + "/auth/login", json=payload)
            duration = elapsed(start)
            assert (
                response.status_code == 200
                and "no-store" in response.headers["cache-control"]
            )
            return response.json()["token"], duration

        warm, _ = sign_in()
        login.logout(warm)
        samples = [sign_in() for _ in range(5)]
        tokens = [token for token, _ in samples]
        assert len(set(tokens)) == 5
        headers = [{"Authorization": "Bearer " + token} for token in tokens]
        path = prefix + "/tenants/fixture/account"

        def read(lane):
            start = perf_counter()
            response = clients[lane].get(path, headers=headers[lane])
            duration = elapsed(start)
            assert (
                response.status_code == 200
                and "no-store" in response.headers["cache-control"]
            )
            data = response.json()
            assert data["tenant"] == "fixture" and data["subject"] == "viewer"
            assert data["product"] == product and data["method"] == "password"
            return duration

        for lane in range(4):
            read(lane)
        serial = [read(0) for _ in range(30)]

        def batch(lane):
            return [read(lane) for _ in range(10)]

        with ThreadPoolExecutor(max_workers=4) as pool:
            start = perf_counter()
            parallel = [item for group in pool.map(batch, range(4)) for item in group]
            batch_ms = elapsed(start)
        assert len(parallel) == 40
        other = prefix + "/tenants/other/account"
        assert clients[0].get(other, headers=headers[0]).status_code == 403
        for token, header in zip(tokens, headers, strict=True):
            login.logout(token)
            assert clients[0].get(path, headers=header).status_code == 401
        return {
            "product": product,
            "login": summarize([duration for _, duration in samples]),
            "serial": summarize(serial),
            "parallel": summarize(parallel),
            "batch_ms": batch_ms,
        }


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--reverse",
        action="store_true",
        help="Reverse the order to check for position effects",
    )
    options = parser.parse_args()
    catalog = Path(__file__).resolve().parents[2] / "products/catalog.toml"
    products = tomllib.loads(catalog.read_text())["products"]
    assert len(products) == 14
    with disposable() as (fresh, _):
        for product in sorted(products, reverse=options.reverse):
            engine = fresh("timing_" + product)
            try:
                print(json.dumps(measure(product, engine)), flush=True)
            finally:
                engine.dispose()


if __name__ == "__main__":
    run()
