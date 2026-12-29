"""Synthetic product read timings. Run explicitly, without accepting connection parameters."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from importlib import import_module
import json
import secrets
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from ithute_shared.login import ProductLogin, initialize

from .measure import summarize
from .rehearse import disposable, elapsed


def unused(*_):
    raise AssertionError("Unexpected provider call")


def fixture(product, engine, tenant, other):
    module = "ithute_" + product
    m = import_module(module + ".storage")
    api = import_module(module)
    logic = import_module(module + ".service")
    m.initialize(engine)
    sessions = sessionmaker(engine)
    with sessions.begin() as db:
        db.add_all(m.Account(tenant_id=t) for t in (tenant, other))
        db.flush()
        if product == "customer_operations":
            path = "application/review"
            service = logic.Customers(
                sessions, lambda t, c: logic.Plan(t, c, True, False, 21), unused, unused
            )
            permissions = ["platform.owner", "customer.read"]
            for org in (tenant, other):
                db.add(
                    m.Application(
                        tenant_id=org,
                        applicant=uuid4(),
                        company_name=str(org),
                        plan_code="test",
                    )
                )
        elif product == "hardware":
            path = "equipment"
            service = logic.Hardware(sessions, unused, unused)
            permissions = ["platform.owner", "hardware.read"]
            for org in (tenant, other):
                for n in range(25):
                    db.add(
                        m.Equipment(
                            tenant_id=org,
                            name=str(org),
                            tag=f"TEST-{n:02d}",
                            server_id=uuid4(),
                        )
                    )
        elif product == "developer":
            path = "reviews/pending"
            service = logic.Developer(sessions, unused, unused)
            permissions = ["platform.owner", "developer.step_up", "developer.review"]
            for org in (tenant, other):
                for n in range(25):
                    db.add(
                        m.Request(
                            tenant_id=org,
                            owner_user_id=uuid4(),
                            product="billing",
                            justification=f"Synthetic integration {n}",
                        )
                    )
        else:
            raise ValueError("Unknown product")
    return api.create_app, path, service, permissions


def measure(product, engine):
    tenant, other = uuid4(), uuid4()
    initialize(engine, product)
    login = ProductLogin(product, engine)
    create, resource, service, permissions = fixture(product, engine, tenant, other)
    app = create(verify=login, service=service)
    password = secrets.token_urlsafe(28)
    name = "reviewer@example.invalid"
    login.provision(str(tenant), str(uuid4()), name, permissions, password=password)
    root = "/api/v1/" + product
    path = f"{root}/tenants/{tenant}/{resource}"
    with ExitStack() as stack:
        clients = [stack.enter_context(TestClient(app)) for _ in range(4)]
        result = clients[0].post(
            root + "/auth/login",
            json=dict(username=name, tenant=str(tenant), password=password),
        )
        assert result.status_code == 200
        token = result.json()["token"]
        headers = {"Authorization": "Bearer " + token}

        def read(lane):
            started = perf_counter()
            response = clients[lane].get(path, headers=headers)
            duration = elapsed(started)
            assert (
                response.status_code == 200
                and "no-store" in response.headers["cache-control"]
            )
            data = response.json()
            if product == "hardware":
                assert len(data) == 25 and all(
                    item["name"] == str(tenant) for item in data
                )
            elif product == "developer":
                assert len(data["items"]) == 25 and not data["more"]
                assert all(item["tenant_id"] == str(tenant) for item in data["items"])
            else:
                assert data["tenant_id"] == data["company_name"] == str(tenant)
                assert data["status"] == "pending" and data["trial_days"] == 21
            return duration

        for lane in range(4):
            read(lane)
        serial = [read(0) for _ in range(30)]

        def group(lane):
            return [read(lane) for _ in range(10)]

        with ThreadPoolExecutor(max_workers=4) as pool:
            parallel = [
                duration for batch in pool.map(group, range(4)) for duration in batch
            ]
        assert len(parallel) == 40
        assert (
            clients[0]
            .get(path.replace(str(tenant), str(other)), headers=headers)
            .status_code
            == 403
        )
        login.logout(token)
        assert clients[0].get(path, headers=headers).status_code == 401
        return dict(
            product=product,
            resource=resource,
            serial=summarize(serial),
            parallel=summarize(parallel),
        )


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    with disposable() as (fresh, _):
        for product in ("customer_operations", "developer", "hardware"):
            engine = fresh("workflow_" + product)
            try:
                print(json.dumps(measure(product, engine)), flush=True)
            finally:
                engine.dispose()


if __name__ == "__main__":
    run()
