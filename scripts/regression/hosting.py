"""Loopback-only contract tests. Uses a fresh empty hosting_tmp database."""

from concurrent.futures import ThreadPoolExecutor
import os
from dataclasses import replace
from fastapi import HTTPException
from threading import Barrier
import time
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import sessionmaker

from ithute_shared import ProductSession
from ithute_hosting import create_app
from ithute_hosting.service import (
    Hosting,
    Package,
    Placement,
    Actor,
    ProvisionReceipt,
    reconcile_provision,
)
from ithute_hosting.storage import (
    initialize,
    Account,
    Audit,
    HostingDatabase,
    HostingProject,
)


def race(call):
    ready = Barrier(2)

    def worker(n):
        ready.wait(timeout=10)
        return call(n)

    with ThreadPoolExecutor(2) as pool:
        return list(pool.map(worker, (1, 2)))


def run():
    port = int(os.environ["PGPORT"])
    engine = create_engine(
        f"postgresql+psycopg://postgres@127.0.0.1:{port}/hosting_tmp",
        hide_parameters=True,
    )
    initialize(engine)
    sessions = sessionmaker(engine)
    tenant, user, node, second = uuid4(), uuid4(), uuid4(), uuid4()
    with sessions.begin() as db:
        db.add_all([Account(tenant_id=t) for t in (tenant, second)])
    plan = Package(
        tenant, uuid4(), "test", "Sample", True, 1024, 1000, 512, 1, 1024, 1, 1024, 1024
    )

    def placement(**request):
        assert request["tenant_id"] == tenant
        if unavailable:
            raise TimeoutError("synthetic agent outage")
        return Placement(tenant, node, "test", 1)

    service = Hosting(
        sessions,
        lambda org: plan,
        lambda org, domain: None,
        placement,
        lambda token: "fixture-only",
    )

    async def verify(token):
        return ProductSession(
            "hosting",
            str(user),
            str(tenant),
            frozenset({"hosting.manage"}),
            int(time.time()) + 120,
        )

    with TestClient(create_app(verify=verify, service=service)) as client:

        def create(path, **data):
            return client.post(
                f"/api/v1/hosting/tenants/{tenant}/{path}",
                json=data,
                headers={"Authorization": "Bearer synthetic"},
            ).status_code

        unavailable = True
        assert (
            create(
                "projects", name="attempt", runtime="static", accept_hosting_rules=True
            )
            == 503
        )
        with sessions() as db:
            assert db.scalar(select(HostingProject)) is None
            assert db.scalar(select(Audit)) is None
        unavailable = False
        assert sorted(
            race(
                lambda n: create(
                    "projects",
                    name=f"app-{n}",
                    runtime="static",
                    accept_hosting_rules=True,
                )
            )
        ) == [201, 402]
        with sessions() as db:
            key = db.scalar(select(HostingProject.id))
        unavailable = True
        assert (
            create(
                "databases", name="attempt", engine="postgresql", project_id=str(key)
            )
            == 503
        )
        with sessions() as db:
            assert db.scalar(select(HostingDatabase)) is None
            assert len(db.scalars(select(Audit)).all()) == 1
        unavailable = False
        assert sorted(
            race(
                lambda n: create(
                    "databases",
                    name=f"test{n}",
                    engine="postgresql",
                    project_id=str(key),
                )
            )
        ) == [201, 402]
    try:
        with sessions.begin() as db:
            row = db.scalar(select(HostingDatabase))
            row.tenant_id = second
    except IntegrityError as exc:
        assert exc.orig.sqlstate == "23503"
    else:
        raise AssertionError("Cross-tenant database reference was accepted")
    try:
        initialize(engine)
    except ProgrammingError as exc:
        assert exc.orig.sqlstate == "42P06"
    else:
        raise AssertionError("Existing schema should be preserved")
    with sessions() as db:
        assert db.scalar(select(HostingDatabase.tenant_id)) == tenant
        assert db.scalar(select(HostingProject.id)) == key
        assert len(list(db.scalars(select(Audit)))) == 2

    with sessions() as db:
        row = db.scalars(select(HostingDatabase)).one()
        assert row.status == "queued" and row.internal_host is None
        receipt = ProvisionReceipt(
            tenant,
            row.id,
            key,
            node,
            "postgresql",
            row.database_name,
            True,
            "db.fixture.invalid",
        )
    operator = Actor(uuid4())

    def record(outcome):
        with sessions.begin() as db:
            return reconcile_provision(db, tenant, operator, outcome)

    for code, change in [
        (404, dict(tenant_id=second)),
        (409, dict(node_id=uuid4())),
        (409, dict(project_id=None)),
        (409, dict(engine="mysql")),
        (422, dict(hostname="invalid/host")),
    ]:
        try:
            record(replace(receipt, **change))
        except HTTPException as exc:
            assert exc.status_code == code
        else:
            raise AssertionError("Accepted invalid provision receipt")
    with sessions() as db:
        assert (
            reconcile_provision(
                db, tenant, operator, replace(receipt, ready=False, hostname=None)
            )
            == "failed"
        )
        db.rollback()
    assert race(lambda _: record(receipt)) == ["ready", "ready"]
    try:
        record(replace(receipt, ready=False, hostname=None))
    except HTTPException as exc:
        assert exc.status_code == 409
    else:
        raise AssertionError("Replaced a completed provision")
    with sessions() as db:
        row = db.scalars(select(HostingDatabase)).one()
        assert row.internal_host == receipt.hostname and row.status == "ready"
        assert row.completed_at is not None and row.encrypted_password == "fixture-only"
        events = db.scalars(select(Audit)).all()
        assert len(events) == 3
        assert sum(e.action == "hosting.database.ready" for e in events) == 1
        assert all("fixture-only" not in e.details for e in events)
    engine.dispose()
    print(
        "Hosting limit races, tenant references, audit and schema preservation passed"
    )


if __name__ == "__main__":
    run()
