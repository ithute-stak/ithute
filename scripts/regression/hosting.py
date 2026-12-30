"""Loopback-only contract tests. Uses a fresh empty hosting_tmp database."""

from concurrent.futures import ThreadPoolExecutor
import os
from dataclasses import replace
from fastapi import HTTPException
from threading import Barrier
import time
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event as sql_events, select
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
    usage,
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

    def refuse_change(change):
        with sessions() as db:
            change(db)
            db.flush()
            try:
                reconcile_provision(db, tenant, operator, receipt)
            except HTTPException as exc:
                assert exc.status_code == 409
            else:
                raise AssertionError("Unreconciled provision history was accepted")
            db.rollback()

    def event(db, action):
        return db.scalars(
            select(Audit).where(
                Audit.resource_id == receipt.database_id,
                Audit.action == "hosting.database." + action,
            )
        ).one()

    refuse_change(lambda db: setattr(db.get(HostingProject, key), "node_id", uuid4()))
    refuse_change(
        lambda db: setattr(
            db.get(HostingDatabase, receipt.database_id),
            "internal_host",
            "prior.invalid",
        )
    )
    refuse_change(lambda db: setattr(event(db, "create"), "details", "{}"))
    refuse_change(lambda db: setattr(event(db, "create"), "actor", uuid4()))
    refuse_change(lambda db: setattr(event(db, "create"), "tenant_id", second))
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
        assert (
            reconcile_provision(
                db, tenant, operator, replace(receipt, ready=False, hostname=None)
            )
            == "failed"
        )
        db.rollback()
    assert race(lambda _: record(receipt)) == ["ready", "ready"]
    refuse_change(lambda db: db.delete(event(db, "ready")))
    refuse_change(lambda db: setattr(event(db, "ready"), "details", "{}"))
    refuse_change(lambda db: setattr(db.get(HostingProject, key), "node_id", uuid4()))
    refuse_change(
        lambda db: setattr(
            db.get(HostingDatabase, receipt.database_id), "completed_at", None
        )
    )

    def duplicate(db):
        existing = event(db, "ready")
        db.add(
            Audit(
                tenant_id=tenant,
                actor=operator.id,
                action=existing.action,
                resource=existing.resource,
                resource_id=existing.resource_id,
                details=existing.details,
            )
        )

    refuse_change(duplicate)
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
    # Leave the completed reservation intact. Use a separate slot for each race.
    plan = replace(plan, hosting_database_limit=2, hosting_database_storage_mb=2048)
    with TestClient(create_app(verify=verify, service=service)) as client:
        client.headers["Authorization"] = "Bearer synthetic"
        url = f"/api/v1/hosting/tenants/{tenant}/databases"
        def queue(name):
            response = client.post(url, json={
                "engine": "postgresql", "project_id": str(key), "name": name,
            })
            assert response.status_code == 201
            return {k: response.json()[k] for k in (
                "id", "project_id", "node_id", "database_name", "engine", "storage_mb",
            )}
        def cancel(change):
            return client.post(url + "/cancel", json=change).status_code

        change = queue("cancelme")
        # The restored row can still name the right operator when its audit
        # belongs to someone else. Neither caller may free that slot.
        reservation_id = UUID(change["id"])
        creation = select(Audit).where(
            Audit.resource_id == reservation_id,
            Audit.action == "hosting.database.create",
        )
        with sessions.begin() as db:
            entry = db.scalars(creation).one()
            assert entry.actor == user
            entry.actor = uuid4()
            prior_usage = usage(db, tenant)
        assert race(lambda _: cancel(change)) == [409, 409]
        with sessions.begin() as db:
            row = db.get(HostingDatabase, reservation_id)
            assert row.status == "queued" and row.completed_at is None
            assert usage(db, tenant) == prior_usage
            assert db.scalars(select(Audit.action).where(
                Audit.resource_id == reservation_id
            )).all() == ["hosting.database.create"]
            db.scalars(creation).one().actor = user
        print("Hosting conflicting creator blocked both cancellations and preserved quota")
        assert sorted(race(lambda _: cancel(change))) == [200, 409]
        late = replace(receipt, database_id=UUID(change["id"]), name="cancelme")
        try:
            record(late)
        except HTTPException as exc:
            assert exc.status_code == 409
        else:
            raise AssertionError("A late receipt revived a cancelled reservation")

        # Commit a real cancellation on a second connection after PostgreSQL
        # has computed the database count but before the reader returns it.
        reviewed = queue("midread")
        with sessions() as reader:
            before = usage(reader, tenant)
            assert before["hosting_database_count"] == 2
            statements = []

            def interrupt_read(conn, cursor, statement, parameters, context, many):
                statements.append(statement)
                if HostingDatabase.__tablename__ in statement and "count(" in statement.lower():
                    assert cancel(reviewed) == 200

            connection = reader.connection()
            sql_events.listen(connection, "after_cursor_execute", interrupt_read)
            try:
                observed = usage(reader, tenant)
            finally:
                sql_events.remove(connection, "after_cursor_execute", interrupt_read)
            assert observed == before, "Usage mixed two different reservation states"
            assert len(statements) == 1
        with sessions() as reader:
            after = usage(reader, tenant)
            assert after == {
                **before,
                "hosting_database_count": 1,
                "hosting_database_storage_bytes": (
                    before["hosting_database_storage_bytes"] - reviewed["storage_mb"] * 1024**2
                ),
            }
            assert all(value == 0 for value in usage(reader, second).values())
        print("Hosting usage preserved one snapshot across a concurrent cancellation")

        change = queue("racing")
        pending = replace(receipt, database_id=UUID(change["id"]), name="racing")
        def compete(lane):
            if lane == 1:
                return cancel(change)
            try:
                assert record(pending) == "ready"
                return 200
            except HTTPException as exc:
                return exc.status_code
        assert sorted(race(compete)) == [200, 409]
        assert cancel(change) == 409
    with sessions() as db:
        original = db.get(HostingDatabase, receipt.database_id)
        assert original.status == "ready" and original.internal_host == receipt.hostname
        assert db.get(HostingDatabase, late.database_id).status == "cancelled"
        final = db.get(HostingDatabase, pending.database_id)
        assert final.status in ("cancelled", "ready")
        actions = list(db.scalars(select(Audit.action).where(Audit.resource_id == final.id)))
        assert actions.count("hosting.database." + final.status) == 1
        assert len(actions) == 2
    print("Hosting cancellation, quota release and competing receipt passed")
    engine.dispose()
    print(
        "Hosting limit races, tenant references, audit and schema preservation passed"
    )


if __name__ == "__main__":
    run()
