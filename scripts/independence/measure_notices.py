"""Concurrent local inbox paging. Uses disposable PostgreSQL and synthetic notices."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from pathlib import Path
import secrets
from threading import Barrier
from time import perf_counter
import tomllib

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from ithute_shared.login import ProductLogin, initialize
from ithute_shared.login.notices import ProductInbox, metadata, notices
from ithute_shared.login.storage import accounts

from .measure import summarize
from .rehearse import disposable, elapsed


def measure(product, engine):
    initialize(engine, product)
    metadata.create_all(engine)
    login = ProductLogin(product, engine)
    app = FastAPI()
    login.install(app, product)
    ProductInbox(login).install(app)
    count = 1001
    tenants = ("east", "west")
    tokens = {}
    for tenant in tenants:
        password = secrets.token_urlsafe(24)
        login.provision(tenant, "operator", "reader", [], password=password)
        tokens[tenant] = login.local(tenant, "reader", password)["token"]
    # Only fixture creation bypasses the producer. Identical timestamps force
    # every page to use its ID tie-breaker. Both tenants use the same event keys.
    with engine.begin() as db:
        for lane, tenant in enumerate(tenants):
            key = db.execute(
                select(accounts.c.id).filter_by(tenant=tenant)
            ).scalar_one()
            db.execute(
                notices.insert(),
                [
                    dict(
                        account=key,
                        event=str(i),
                        id=f"{lane * count + i + 1:032x}",
                        title=tenant,
                        body="Fixture",
                        created=100,
                        visible=True,
                    )
                    for i in range(count)
                ],
            )
    with ExitStack() as stack:
        clients = [stack.enter_context(TestClient(app)) for _ in range(4)]
        barrier = Barrier(len(clients), timeout=30)

        def browse(lane):
            index = lane % 2
            tenant = tenants[index]
            headers = {"Authorization": "Bearer " + tokens[tenant]}
            path = f"/api/v1/{product}/tenants/{tenant}/inbox"
            client = clients[lane]
            ids, timings = [], []
            barrier.wait()
            while len(ids) < count:
                params = {"before": ids[-1]} if ids else {}
                start = perf_counter()
                response = client.get(path, headers=headers, params=params)
                timings.append(elapsed(start))
                assert response.status_code == 200
                assert "no-store" in response.headers["cache-control"]
                page = response.json()
                assert len(page["items"]) == min(50, count - len(ids))
                for item in page["items"]:
                    assert item["title"] == tenant and item["read_at"] is None
                    ids.append(item["id"])
                assert page["more"] == (len(ids) < count)
            assert ids == [f"{index * count + i:032x}" for i in range(count, 0, -1)]
            foreign = f"{(1-index)*count+1:032x}"
            assert (
                client.get(
                    path, headers=headers, params={"before": foreign}
                ).status_code
                == 404
            )
            return timings

        with ThreadPoolExecutor(len(clients)) as workers:
            samples = [
                ms for group in workers.map(browse, range(len(clients))) for ms in group
            ]
        for token in tokens.values():
            login.logout(token)
    return {
        "product": product,
        "visible_per_tenant": count,
        "pages": summarize(samples),
    }


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    catalog = Path(__file__).resolve().parents[2] / "products/catalog.toml"
    products = sorted(tomllib.loads(catalog.read_text())["products"])
    assert len(products) == 14
    with disposable() as (fresh, _):
        for product in products:
            engine = fresh("notices_" + product)
            try:
                print(json.dumps(measure(product, engine)), flush=True)
            finally:
                engine.dispose()


if __name__ == "__main__":
    run()
