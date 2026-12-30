"""Disposable loopback only. No connections to real agents or providers."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os
from threading import Barrier
import time
from uuid import uuid4, UUID
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import sessionmaker
from ithute_shared import ProductSession
from ithute_operations import create_app
from ithute_operations.service import Operations, Observation, Policy, now
from ithute_operations.storage import (
    initialize,
    Account,
    Server,
    Incident,
    Review,
    Sample,
    Audit,
)


def run():
    port = int(os.environ["PGPORT"])
    engine = create_engine(
        f"postgresql+psycopg://postgres@127.0.0.1:{port}/operations_tmp",
        hide_parameters=True,
    )
    initialize(engine)
    sessions = sessionmaker(engine)
    tenant, other, user = uuid4(), uuid4(), uuid4()
    with sessions.begin() as db:
        db.add_all(Account(tenant_id=t) for t in (tenant, other))

    async def verify(token):
        return ProductSession(
            "operations",
            str(user),
            token,
            frozenset(
                {
                    "operations.manage",
                    "operations.read",
                    "operations.collect",
                    "operations.review",
                }
            ),
            int(time.time()) + 180,
        )

    policy = Policy(
        backup_max_age_seconds=3600,
        backup_offsite_max_age_seconds=3600,
        backup_require_offsite=False,
        operations_slo_target=0.99,
    )

    def observe(*_):
        if isinstance(sample, Exception):
            raise sample
        return sample

    service = Operations(sessions, observe, policy)
    root = "/api/v1/operations/tenants/"
    path = root + str(tenant) + "/servers"

    def race(fn):
        barrier = Barrier(2)

        def worker(_):
            barrier.wait(timeout=10)
            return fn()

        with ThreadPoolExecutor(2) as pool:
            return list(pool.map(worker, [0, 1]))

    with TestClient(create_app(service=service, verify=verify)) as client:
        client.headers["Authorization"] = "Bearer " + str(tenant)
        results = race(
            lambda: client.post(
                path, json={"name": "Synthetic", "hostname": "node.example.invalid"}
            )
        )
        assert sorted(r.status_code for r in results) == [201, 409]
        key = UUID(next(r.json()["id"] for r in results if r.status_code == 201))
        url = path + "/" + str(key)
        stamp = now() - timedelta(seconds=10)
        sample = Observation(
            tenant_id=tenant,
            server_id=key,
            observed_at=stamp,
            cpu=10,
            memory=15,
            disks=[95],
            docker_installed=True,
            docker_reachable=True,
            backup_finished=stamp,
            backup_success=True,
            repository_healthy=True,
            applications={"hosting": "ok"},
        )
        assert all(
            r.status_code == 200 for r in race(lambda: client.post(url + "/refresh"))
        )
        problems = client.get(url + "/incidents").json()
        assert len(problems) == 1 and problems[0]["code"] == "disk_pressure"
        original = sample
        for sample, expected in [
            (TimeoutError("fixture endpoint"), 503),
            (original.model_copy(update={"tenant_id": other}), 503),
            (original.model_copy(update={"server_id": uuid4()}), 503),
            (
                original.model_copy(update={"observed_at": now() + timedelta(days=1)}),
                409,
            ),
            (
                original.model_copy(
                    update={"observed_at": stamp - timedelta(seconds=1)}
                ),
                409,
            ),
            (original.model_copy(update={"disks": [20]}), 409),
        ]:
            failed = client.post(url + "/refresh")
            assert (
                failed.status_code == expected and "fixture endpoint" not in failed.text
            )
            assert client.get(url + "/incidents").json() == problems
        sample = original
        print("Operations failed observations preserved the active incident")
        ack = url + "/incidents/" + problems[0]["id"] + "/acknowledge"
        assert all(r.status_code == 200 for r in race(lambda: client.post(ack)))
        request = url + "/reviews/" + str(uuid4())
        assert all(
            r.status_code == 202
            for r in race(lambda: client.put(request, json={"kind": "agent.ping"}))
        )
        assert (
            client.get(
                url.replace(str(tenant), str(other)),
                headers={"Authorization": "Bearer " + str(other)},
            ).status_code
            == 404
        )
        thresholds = root + str(tenant) + "/thresholds"
        query = {"hostname": "node.example.invalid"}
        before = client.get(thresholds, params=query).json()
        change = dict(
            server_id=str(key), hostname=query["hostname"], revision=before["revision"],
            previous=before["limits"], limits=dict(before["limits"], cpu_alert_percent=75),
        )
        responses = race(lambda: client.post(thresholds, json=change))
        assert sorted(r.status_code for r in responses) == [200, 409]
        after = client.get(thresholds, params=query).json()
        assert after == {**before, "limits": change["limits"], "revision": before["revision"] + 1}
        assert client.get(url + "/incidents").json()[0]["status"] == "acknowledged"
        sample = sample.model_copy(update={"observed_at": now(), "disks": [20]})
        assert client.post(url + "/refresh").json()["status"] == "healthy"
    try:
        initialize(engine)
    except ProgrammingError as exc:
        assert exc.orig.sqlstate == "42P06"
    else:
        raise AssertionError("Existing schema accepted")
    with sessions() as db:
        assert db.scalars(select(Server)).one().id == key
        assert db.scalars(select(Incident)).one().status == "resolved"
        assert db.scalars(select(Review)).one().kind == "agent.ping"
        assert len(db.scalars(select(Sample)).all()) == 2
        actions = list(db.scalars(select(Audit.action)))
        assert all(
            actions.count(action) == 1
            for action in [
                "server.register",
                "thresholds.update",
                "incident.open",
                "incident.acknowledge",
                "incident.resolve",
                "review.request",
            ]
        )
    with TestClient(create_app(service=service, verify=verify)) as client:
        client.headers["Authorization"] = "Bearer " + str(tenant)
        review_path = root + str(tenant) + "/incident-review"
        sample = sample.model_copy(update={"observed_at": now(), "disks": [99]})
        assert client.post(url + "/refresh").status_code == 200
        alert, = client.get(review_path, params=query).json()
        assert alert["incident_id"] != problems[0]["id"]
        status_path = url + "/incidents/" + alert["incident_id"] + "/status"
        assert client.get(status_path).json()["status"] == "open"
        attempts = race(lambda: client.post(review_path, json=alert))
        assert sorted(r.status_code for r in attempts) == [200, 409]
        receipt = next(r.json() for r in attempts if r.status_code == 200)
        assert receipt == {**alert, "status": "acknowledged", "audit_id": receipt["audit_id"]}
        assert client.post(review_path, json=alert).status_code == 409
        assert client.post(ack, headers={"Authorization": "Bearer " + str(other)}).status_code == 403
        assert "disk_pressure" in client.get(url).json()["unresolved"]
        with sessions() as db:
            event = db.scalars(select(Audit).where(
                Audit.reference == UUID(alert["incident_id"]),
                Audit.action == "incident.acknowledge",
            )).one()
            assert event.id == UUID(receipt["audit_id"])
            assert event.actor == user and event.server_id == key
        sample = TimeoutError("synthetic provider outage")
        assert client.post(url + "/refresh").status_code == 503
        expected = {k: alert[k] for k in ("tenant_id", "server_id", "incident_id", "code", "hostname")}
        for result in race(lambda: client.get(status_path)):
            assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
            assert result.json() == dict(expected, status="acknowledged", revision=2)
        with sessions() as db:
            assert db.scalars(select(Audit).filter_by(
                action="incident.acknowledge", reference=UUID(alert["incident_id"])
            )).one().id == event.id
        print("Concurrent incident acknowledgement preserved one audited receipt")
    print(
        "Operations tenant isolation, concurrent refresh, incident recovery and schema retention passed"
    )


if __name__ == "__main__":
    run()
