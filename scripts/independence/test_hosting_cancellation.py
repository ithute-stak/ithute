"""Recover queued Hosting reservations without contacting a provisioning agent."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from secrets import token_urlsafe
from time import time
from uuid import UUID, uuid4


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from sqlalchemy.orm import sessionmaker
    from ithute_hosting import create_app
    from ithute_hosting.service import Hosting, Package, Placement
    from ithute_hosting.storage import Account, Audit, HostingDatabase, initialize
    from ithute_shared.login import ProductLogin, initialize as initialize_login
    from ithute_shared.licensing import ProductLicenses, Subscription
    from .rehearse import disposable, snapshot

    tenant, owner, reviewer, node = [uuid4() for _ in range(4)]
    root = "/api/v1/hosting"
    prefix = f"{root}/tenants/{tenant}"
    path = prefix + "/databases"
    cancel = path + "/cancel"
    plan = Package(
        tenant, uuid4(), "test", "Local", True, 1024, 1000, 512, 1, 1024, 1, 1024, 1024
    )

    def unavailable(*args, **kwargs):
        raise AssertionError("Restore tried to allocate a resource")

    def connect(engine, *, provision=False, active=True, offline=False):
        service = Hosting(
            sessionmaker(engine),
            unavailable if offline else lambda scope: plan,
            unavailable,
            (
                (lambda **kwargs: Placement(tenant, node, "local", 1))
                if provision
                else unavailable
            ),
            (lambda _: "fixture-only") if provision else unavailable,
        )
        app = create_app(verify=login, service=service)
        ProductLicenses(
            "hosting",
            {"solo": {"hosting": ["reserve"]}},
            [
                Subscription(
                    str(tenant),
                    "solo",
                    "active" if active else "canceled",
                    0,
                    int(time()) + 900,
                )
            ],
            required={"hosting.read": "reserve", "hosting.manage": "reserve"},
        ).install(app)
        return TestClient(app, follow_redirects=False)

    def sign_in(client, subject):
        response = client.post(
            root + "/auth/login",
            json=dict(
                username=str(subject), password=passwords[subject], tenant=str(tenant)
            ),
        )
        assert response.status_code == 200
        return {"Authorization": "Bearer " + response.json()["token"]}

    with disposable() as (fresh, pg):
        source, clean, damaged, auth = (
            fresh("cancel_" + key) for key in ("source", "clean", "damaged", "auth")
        )
        try:
            initialize(source)
            initialize_login(auth, "hosting")
            login = ProductLogin("hosting", auth)
            passwords = {user: token_urlsafe(24) for user in [owner, reviewer]}
            for actor, password in passwords.items():
                login.provision(
                    str(tenant),
                    str(actor),
                    str(actor),
                    ["hosting.read", "hosting.manage"],
                    password=password,
                )
            with source.begin() as db:
                db.execute(Account.__table__.insert(), {"tenant_id": tenant})
            with connect(source, provision=True) as client:
                headers = sign_in(client, owner)
                other = sign_in(client, reviewer)
                client.headers.update(headers)
                assert (
                    client.post(
                        path, json=dict(engine="postgresql", name="offline")
                    ).status_code
                    == 201
                )
                (row,) = client.get(path).json()["items"]
                review = {
                    k: row[k]
                    for k in (
                        "id",
                        "node_id",
                        "project_id",
                        "database_name",
                        "engine",
                        "storage_mb",
                    )
                }
                assert row["status"] == "queued" and row["project_id"] is None
                usage = client.get(prefix + "/usage").json()
                assert usage["hosting_database_count"] == 1
                assert (
                    usage["hosting_database_storage_bytes"]
                    == review["storage_mb"] * 1024**2
                )

            receipt = cancel + "/status?id=" + review["id"]
            expected = dict(review, tenant_id=str(tenant))
            before = snapshot(source)
            pg(
                "pg_dump",
                "-Fc",
                "--schema=hosting",
                "-f",
                "queued.dump",
                "cancel_source",
            )
            for name, engine in (("clean", clean), ("damaged", damaged)):
                pg("pg_restore", "-e", "-1", "-d", "cancel_" + name, "queued.dump")
                assert snapshot(engine) == before

            for offset in (-1, 1):
                with sessionmaker(damaged).begin() as db:
                    creation = db.scalars(select(Audit)).one()
                    reservation = db.scalars(select(HostingDatabase)).one()
                    original = creation.recorded_at
                    updated = reservation.updated_at
                    assert original == reservation.created_at
                    creation.recorded_at += timedelta(days=offset)
                    if offset > 0:
                        reservation.created_at = creation.recorded_at
                shifted = snapshot(damaged)
                with connect(damaged) as client:
                    assert client.post(cancel, headers=headers, json=review).status_code == 409
                    assert client.get(prefix + "/usage", headers=headers).json() == usage
                assert snapshot(damaged) == shifted
                with sessionmaker(damaged).begin() as db:
                    db.scalars(select(Audit)).one().recorded_at = original
                    reservation = db.scalars(select(HostingDatabase)).one()
                    reservation.created_at = original
                    reservation.updated_at = updated
                assert snapshot(damaged) == before
            with sessionmaker(damaged).begin() as db:
                creation = db.scalars(select(Audit)).one()
                assert (
                    creation.actor == owner
                    and creation.action == "hosting.database.create"
                )
                creation.actor = reviewer
            conflict = snapshot(damaged)
            with connect(damaged) as client:
                assert (
                    client.post(cancel, headers=headers, json=review).status_code == 409
                )
                assert (
                    client.post(cancel, headers=other, json=review).status_code == 404
                )
                assert client.get(prefix + "/usage", headers=headers).json() == usage
                assert client.get(receipt, headers=headers).status_code == 409
            assert conflict != before and snapshot(damaged) == conflict

            with connect(clean, active=False) as client:
                assert client.get(receipt, headers=headers).status_code == 403
                assert (
                    client.post(cancel, headers=headers, json=review).status_code == 403
                )
            with connect(clean) as client:
                assert (
                    client.post(cancel, headers=other, json=review).status_code == 404
                )
                client.headers.update(headers)
                plan = replace(plan, hosting_enabled=False)
                assert client.post(cancel, json=review).status_code == 402
                assert snapshot(clean) == before
                plan = replace(plan, hosting_enabled=True)
                assert client.get(receipt).json() == dict(expected, status="queued")
                # Ignore the body. A fresh reader must reconcile status and quota.
                assert client.post(cancel, json=review).status_code == 200
            committed = snapshot(clean)
            recovered = fresh("cancel_recovered")
            try:
                pg("pg_dump", "-Fc", "--schema=hosting", "-f", "saved.dump", "cancel_clean")
                pg("pg_restore", "-e", "-1", "-d", "cancel_recovered", "saved.dump")
                assert snapshot(recovered) == committed

                def observe(_):
                    with connect(recovered, offline=True) as reader:
                        result = reader.get(receipt, headers=headers)
                        assert result.status_code == 200
                        assert "no-store" in result.headers["cache-control"]
                        assert result.json() == dict(expected, status="cancelled")
                        assert reader.get(receipt, headers=other).status_code == 404
                        return True

                with ThreadPoolExecutor(4) as readers:
                    assert list(readers.map(observe, range(4))) == [True] * 4
                assert snapshot(recovered) == committed
                with sessionmaker(recovered).begin() as db:
                    db.scalar(select(Audit).where(
                        Audit.action == "hosting.database.cancelled"
                    )).actor = reviewer
                changed = snapshot(recovered)
                with connect(recovered, offline=True) as reader:
                    assert reader.get(receipt, headers=headers).status_code == 409
                assert changed != committed and snapshot(recovered) == changed
            finally:
                recovered.dispose()

            with connect(clean) as client:
                client.headers.update(headers)
                (current,) = client.get(path).json()["items"]
                assert all(current[k] == v for k, v in review.items())
                assert current["status"] == "cancelled"
                assert client.get(prefix + "/usage").json() == {
                    **usage,
                    "hosting_database_count": 0,
                    "hosting_database_storage_bytes": 0,
                }
                assert client.post(cancel, json=review).status_code == 409
                assert client.post(root + "/auth/logout").status_code == 200
                assert client.get(path).status_code == 401
                assert client.get(receipt).status_code == 401
                assert snapshot(clean) == committed

            with sessionmaker(clean)() as db:
                final = db.scalars(select(HostingDatabase)).one()
                assert final.id == UUID(review["id"]) and final.completed_at is not None
                assert final.created_at <= final.completed_at
                entries = db.scalars(select(Audit)).all()
                cancelled = next(e for e in entries if e.action == "hosting.database.cancelled")
                assert cancelled.recorded_at == final.completed_at
                assert sorted(e.action for e in entries) == [
                    "hosting.database.cancelled",
                    "hosting.database.create",
                ]
                assert all(
                    e.actor == owner
                    and e.tenant_id == tenant
                    and e.resource_id == final.id
                    for e in entries
                )
            assert snapshot(source) == before and snapshot(damaged) == conflict
        finally:
            for engine in (source, clean, damaged, auth):
                engine.dispose()
    print("Four offline requester receipts matched after restore and refused audit drift")
    print(
        "Hosting restored cancellation, conflicting owner, quota, licence and replay passed"
    )


if __name__ == "__main__":
    run()
