"""Exercise Hardware transactions with synthetic data on loopback PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
import os
from dataclasses import replace
from threading import Barrier
from time import time
from uuid import uuid4
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import sessionmaker
from ithute_shared import ProductSession
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_hardware import create_app
from ithute_hardware.service import Hardware, Binding, VerifiedReading
from ithute_hardware.storage import (
    initialize,
    Account,
    Audit,
    Reading,
    Equipment,
    Incident,
)


def run():
    port = int(os.environ["PGPORT"])
    engine = create_engine(
        f"postgresql+psycopg://postgres@127.0.0.1:{port}/hardware_tmp",
        hide_parameters=True,
    )
    initialize(engine)
    sessions = sessionmaker(engine)
    tenant, server, actor = uuid4(), uuid4(), uuid4()
    with sessions.begin() as db:
        db.add(Account(tenant_id=tenant))

    async def verify(token):
        return ProductSession(
            "hardware",
            str(actor),
            str(tenant),
            frozenset(
                {
                    "platform.owner",
                    "hardware.read",
                    "hardware.manage",
                    "hardware.collect",
                }
            ),
            int(time()) + 120,
        )

    value = VerifiedReading(
        tenant,
        server,
        str(server),
        uuid4().hex,
        int(time()),
        {
            "schema_version": 1,
            "thermal": {"zones_seen": 1, "max_celsius": 98},
            "memory": {"total_kb": 20, "available_kb": 3},
        },
    )
    source = Binding(tenant, server, "Synthetic")
    observation = value

    def provide(item):
        if isinstance(item, Exception):
            raise item
        return item

    service = Hardware(
        sessions, lambda *_: provide(source), lambda *_: provide(observation)
    )
    app = create_app(verify=verify, service=service)

    # Same owner, same database, same reviewed payload. Only the licence
    # differs. Rejected confirmations must not consume either review.
    restricted = create_app(verify=verify, service=service)
    policy = ProductLicenses(
        "hardware", {"limited": {"hardware": ["manage"]}},
        [Subscription(str(tenant), "limited", "active", 0, int(time()) + 600)],
        required={"hardware.manage": "manage", "hardware.read": "view"},
    )
    policy.install(restricted)
    assert policy.permits(str(tenant), "hardware.manage")
    assert not policy.permits(str(tenant), "hardware.read")

    def require_read_licence(path, preview):
        with TestClient(restricted, headers=headers) as denied:
            assert denied.get(path, params={"tag": "TEST"}).status_code == 403
            assert denied.post(path, json=preview).status_code == 403

    def race(path, expected, **kwargs):
        gate = Barrier(4, timeout=15)

        def post(_):
            with TestClient(app) as client:
                gate.wait()
                return client.post(
                    path, headers={"Authorization": "Bearer synthetic"}, **kwargs
                )

        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(post, range(4)))
        assert sorted(x.status_code for x in results) == [expected, 409, 409, 409]
        return next(x.json() for x in results if x.status_code == expected)

    url = f"/api/v1/hardware/tenants/{tenant}/equipment"
    row = race(url, 201, json={"tag": "test", "server_id": str(server)})
    collect = url + "/" + row["id"] + "/collect"
    race(collect, 200)
    headers = {"Authorization": "Bearer synthetic"}
    with TestClient(app, raise_server_exceptions=False) as client:
        fresh = replace(value, nonce=uuid4().hex, issued=value.issued + 1)
        for observation, expected in [
            (TimeoutError("fixture endpoint"), 503),
            (None, 403),
            (replace(fresh, tenant_id=uuid4()), 403),
            (replace(fresh, server_id=uuid4()), 403),
            (replace(fresh, agent_id="other"), 403),
            (replace(fresh, issued=int(time()) + 600), 409),
            (replace(fresh, nonce=value.nonce), 409),
            (replace(fresh, payload={"schema_version": False}), 422),
        ]:
            response = client.post(collect, headers=headers)
            assert response.status_code == expected, (response.status_code, expected)
            assert "fixture endpoint" not in response.text
        observation = fresh
        for source, expected in [
            (ConnectionError("fixture endpoint"), 503),
            (Binding(uuid4(), server, "Wrong tenant"), 404),
            (Binding(tenant, server, "Reassigned"), 409),
        ]:
            response = client.post(collect, headers=headers)
            assert (
                response.status_code == expected
                and "fixture endpoint" not in response.text
            )
    print("Hardware failure isolation and observation validation passed")
    try:
        initialize(engine)
    except ProgrammingError as exc:
        assert exc.orig.sqlstate == "42P06"
    else:
        raise AssertionError("Existing schema changed")
    with sessions() as db:
        assert str(db.scalars(select(Equipment.id)).one()) == row["id"]
        assert db.scalars(select(Reading.nonce)).one() == value.nonce
        assert db.scalars(select(Incident.severity)).one() == "critical"
        assert sorted(db.scalars(select(Audit.action))) == ["collect", "register"]
    # Four reviewers see the same prior window. Only one can change it.
    window = dict(
        equipment_id=row["id"],
        server_id=str(server),
        tag=row["tag"],
        previous=None,
        until=int(time()) + 180,
    )
    # Directory mismatch must block both maintenance paths and the direct
    # acknowledgement before any change can hide an active alert.
    with sessions() as db:
        current = db.scalars(select(Incident)).one()
        incident_id = str(current.id)
    with TestClient(app, headers=headers) as client:
        item = url + "/" + row["id"]
        alert_url = item + "/incidents/" + incident_id
        for source, expected in (
            (TimeoutError("private directory"), 503),
            (Binding(uuid4(), server, "Wrong tenant"), 404),
            (Binding(tenant, server, "Reassigned"), 409),
        ):
            for response in (
                client.post(url + "/maintenance", json=window),
                client.put(item + "/maintenance", json={"until": window["until"]}),
                client.post(alert_url + "/acknowledge"),
            ):
                assert response.status_code == expected
                assert "private directory" not in response.text
            assert client.get(alert_url + "/status").json()["status"] == "open"
    with sessions() as db:
        incident = db.scalars(select(Incident)).one()
        assert not incident.suppressed and incident.acknowledged_by is None
        assert sorted(db.scalars(select(Audit.action))) == ["collect", "register"]
    print("Hardware mismatched directory prevented writes and preserved incident evidence")
    source = Binding(tenant, server, "Synthetic")
    result = race(url + "/maintenance", 200, json=window)
    assert result["until"] == window["until"] and result["equipment_id"] == row["id"]
    with sessions() as db:
        assert db.scalars(select(Incident)).one().suppressed
        assert db.scalars(select(Equipment)).one().maintenance_until == window["until"]
        assert list(db.scalars(select(Audit.action))).count("maintenance") == 1
    race(
        url + "/maintenance",
        200,
        json=window | dict(previous=window["until"], until=None),
    )
    with sessions() as db:
        assert not db.scalars(select(Incident)).one().suppressed
        assert db.scalars(select(Equipment)).one().maintenance_until is None
        assert list(db.scalars(select(Audit.action))).count("maintenance") == 2
    print("Hardware maintenance start and clear races passed")
    incident_path = url.removesuffix("/equipment") + "/incident-review"
    source = Binding(tenant, server, "Synthetic")
    with TestClient(app) as client:
        client.headers.update(headers)
        alert = client.get(incident_path, params={"tag": "TEST"}).json()
        assert alert["revision"] == 4 and alert["severity"] == "critical"
        source = TimeoutError("private directory")
        unavailable = client.post(incident_path, json=alert)
        assert (
            unavailable.status_code == 503
            and "private directory" not in unavailable.text
        )
    source = Binding(tenant, server, "Synthetic")
    require_read_licence(incident_path, alert)
    confirmed = race(incident_path, 200, json=alert)
    with sessions() as db:
        record = db.scalars(select(Audit).filter_by(action="acknowledge")).one()
        incident = db.scalars(select(Incident)).one()
        assert (
            record.reference == incident.id
            and record.actor == incident.acknowledged_by == actor
        )
        assert not incident.resolved
        assert confirmed == alert | dict(acknowledged=True, audit_id=str(record.id))
    source = TimeoutError("unavailable during status check")
    with TestClient(app, headers=headers) as client:
        status = url + "/" + row["id"] + "/incidents/" + alert["incident_id"] + "/status"
        expected = {k: alert[k] for k in ("tenant_id", "server_id", "equipment_id",
                                          "incident_id", "opened", "severity", "tag")}
        result = client.get(status)
        assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
        assert result.json() == dict(expected, status="acknowledged", revision=5, resolved=None)
    print("Hardware incident directory outage and single acknowledgement race passed")
    review = url.removesuffix("/equipment") + "/retirement"
    source = Binding(tenant, server, "Synthetic")
    observation = replace(
        fresh,
        payload={
            "schema_version": 1,
            "thermal": {"zones_seen": 0},
            "memory": {"total_kb": 100, "available_kb": 40},
        },
    )
    with TestClient(app) as client:
        client.headers.update(headers)
        assert client.get(review + "?tag=TEST").status_code == 409
        assert client.post(collect).json()["health"]["status"] == "healthy"
        proposed = client.get(review + "?tag=TEST").json()
        assert proposed["revision"] == 6
        source = TimeoutError("fixture directory")
        assert client.post(item + "/retire").status_code == 503
        failure = client.post(review, json=proposed)
        assert failure.status_code == 503 and "fixture directory" not in failure.text
        source = Binding(tenant, server, "Synthetic")
    require_read_licence(review, proposed)
    print("Hardware read licence enforced for both reviewed writes")
    receipt = race(review, 200, json=proposed)
    with sessions() as db:
        event = db.scalars(select(Audit).filter_by(action="retire")).one()
        assert event.actor == actor and event.reference == event.equipment_id
        assert str(event.equipment_id) == row["id"]
        assert receipt == proposed | dict(retired=True, audit_id=str(event.id))
        assert db.scalars(select(Equipment)).one().retired
        assert db.scalars(select(Incident)).one().resolved == observation.issued
    source = TimeoutError("directory unavailable after commit")
    with TestClient(app) as client:
        client.headers.update(headers)
        # Simulate a lost response after four competing confirmations. Status
        # must return the single committed audit without a second write.
        for _ in range(2):
            state = client.get(item + "/retirement/status")
            assert state.status_code == 200 and "no-store" in state.headers["cache-control"]
            assert state.json() == receipt | dict(revision=proposed["revision"] + 1)
    with sessions() as db:
        assert list(db.scalars(select(Audit.action))).count("retire") == 1
    print("Hardware retirement outage, review race and audit passed")
    window_path = url.removesuffix("/equipment") + "/maintenance-review"
    source = Binding(tenant, server, "Synthetic")
    with TestClient(app, headers=headers) as client:
        assert client.get(window_path, params={"tag": "TEST"}).status_code == 409
        server = uuid4()
        source = Binding(tenant, server, "Second")
        assert client.post(url, json={"tag": "SECOND", "server_id": str(server)}).status_code == 201
        initial = client.get(window_path, params={"tag": "SECOND"}).json()
        assert initial["revision"] == 1 and initial["previous"] is None
        change = dict(initial, until=int(time()) + 600)
        require_read_licence(window_path, change)
        receipt = race(window_path, 200, json=change)
        assert receipt == dict(change, audit_id=receipt["audit_id"])
        active = client.get(window_path, params={"tag": "SECOND"}).json()
        assert active["revision"] == 2 and active["previous"] == change["until"]
        cleared = race(window_path, 200, json=dict(active, until=None))
        assert client.post(window_path, json=change).status_code == 409
        final = client.get(window_path, params={"tag": "SECOND"}).json()
        assert final == dict(initial, revision=3)
    with sessions() as db:
        asset = db.scalars(select(Equipment).filter_by(tag="SECOND")).one()
        assert asset.maintenance_until is None
        audits = db.scalars(select(Audit).filter_by(equipment_id=asset.id, action="maintenance")).all()
        assert len(audits) == 2
        assert {str(a.id) for a in audits} == {receipt["audit_id"], cleared["audit_id"]}
        assert all(a.actor == actor and a.reference == asset.id for a in audits)
    print("Hardware reviewed window race, licence withdrawal and stale replay passed")
    engine.dispose()
    print("Hardware inventory, reading races and schema preservation passed")


if __name__ == "__main__":
    run()
