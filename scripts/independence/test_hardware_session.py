"""Rehearse a Hardware review with separate local accounts and licence snapshots."""

from secrets import token_urlsafe
from time import time
from uuid import uuid4


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from sqlalchemy.orm import sessionmaker
    from ithute_hardware import create_app, storage
    from ithute_hardware.service import Binding, Hardware, VerifiedReading
    from ithute_shared.login import ProductLogin, initialize
    from ithute_shared.licensing import ProductLicenses, Subscription
    from .rehearse import disposable

    tenant, other, server, manager, reader = [uuid4() for _ in range(5)]
    root = "/api/v1/hardware"
    prefix = f"{root}/tenants/{tenant}"
    incident = prefix + "/incident-review"
    retirement = prefix + "/retirement"
    tag = {"tag": "LAB"}
    online = True
    samples = []

    def lookup(org, node):
        assert (org, node) == (tenant, server)
        if not online:
            raise TimeoutError("synthetic directory unavailable")
        return Binding(org, node, "Lab")

    def observe(org, node):
        assert (org, node) == (tenant, server)
        samples.append(node)
        return VerifiedReading(
            org,
            node,
            str(node),
            uuid4().hex,
            int(time()),
            {
                "schema_version": 1,
                "thermal": {"zones_seen": 1, "max_celsius": 99},
                "memory": {"total_kb": 100, "available_kb": 60},
            },
        )

    with disposable() as (fresh, _):
        db = fresh("hardware_session")
        try:
            initialize(db, "hardware")
            storage.initialize(db)
            sessions = sessionmaker(db)
            with sessions.begin() as session:
                session.add_all(storage.Account(tenant_id=t) for t in (tenant, other))
            login = ProductLogin("hardware", db)
            service = Hardware(sessions, lookup, observe)

            def app(features):
                api = create_app(verify=login, service=service)
                ProductLicenses(
                    "hardware",
                    {"local": {"hardware": features}},
                    [
                        Subscription(
                            str(tenant), "local", "active", 0, int(time()) + 900
                        )
                    ],
                    required={"hardware.read": "view", "hardware.manage": "manage"},
                ).install(api)
                return TestClient(api, follow_redirects=False)

            def authenticate(client, subject):
                name = subject.hex + "@example.invalid"
                password = token_urlsafe(24)
                rights = ["hardware.read", "platform.owner"]
                if subject == manager:
                    rights.extend(["hardware.collect", "hardware.manage"])
                login.provision(
                    str(tenant), str(subject), name, rights, password=password
                )
                result = client.post(
                    root + "/auth/login",
                    json=dict(
                        tenant=str(tenant),
                        username=name,
                        password=password,
                    ),
                )
                assert result.status_code == 200
                headers = {"Authorization": "Bearer " + result.json()["token"]}
                grant = client.get(root + "/session", headers=headers).json()
                assert grant["subject"] == str(subject) and set(
                    grant["permissions"]
                ) == set(rights)
                return headers

            with app(["manage", "view"]) as client, app(["manage"]) as restricted:
                owner = authenticate(client, manager)
                viewer = authenticate(client, reader)
                registered = client.post(
                    prefix + "/equipment",
                    json={**tag, "server_id": str(server)},
                    headers=owner,
                )
                assert registered.status_code == 201
                item = prefix + "/equipment/" + registered.json()["id"]
                window_path = prefix + "/maintenance-review"
                candidate = client.get(window_path, params=tag, headers=viewer)
                assert candidate.status_code == 200
                window = dict(candidate.json(), until=int(time()) + 600)
                assert restricted.get(window_path, params=tag, headers=owner).status_code == 403
                assert restricted.post(window_path, json=window, headers=owner).status_code == 403
                assert client.post(window_path, json=window, headers=viewer).status_code == 403
                assert client.post(
                    window_path.replace(str(tenant), str(other)), json=window, headers=owner
                ).status_code == 403
                proposal = client.get(retirement, params=tag, headers=owner).json()
                retirement_state = item + "/retirement/status"
                assert (
                    restricted.get(retirement_state, headers=owner).status_code == 403
                )
                assert client.get(retirement_state, headers=viewer).json() == dict(
                    proposal, retired=False, audit_id=None
                )
                assert (
                    restricted.post(
                        retirement, json=proposal, headers=owner
                    ).status_code
                    == 403
                )
                assert client.post(item + "/collect", headers=owner).status_code == 200
                assert client.post(window_path, json=window, headers=owner).status_code == 409
                current = client.get(window_path, params=tag, headers=owner).json()
                window = dict(current, until=int(time()) + 600)
                preview = client.get(incident, params=tag, headers=owner).json()
                status = item + "/incidents/" + preview["incident_id"] + "/status"
                assert restricted.get(status, headers=owner).status_code == 403
                assert (
                    restricted.post(incident, json=preview, headers=owner).status_code
                    == 403
                )
                assert (
                    client.post(incident, json=preview, headers=viewer).status_code
                    == 403
                )
                assert client.get(status, headers=viewer).json()["status"] == "open"
                # Even direct routes must refuse stale authority. The separate
                # reader can still see the last committed incident during outage.
                online = False
                before = client.get(item, headers=viewer).json()
                for response in (
                    client.post(window_path, json=window, headers=owner),
                    client.post(item + "/collect", headers=owner),
                    client.put(
                        item + "/maintenance",
                        json={"until": int(time()) + 120},
                        headers=owner,
                    ),
                    client.post(
                        status.removesuffix("/status") + "/acknowledge", headers=owner
                    ),
                    client.post(item + "/retire", headers=owner),
                ):
                    assert response.status_code == 503
                    assert "synthetic directory" not in response.text
                assert client.get(item, headers=viewer).json() == before
                assert client.get(status, headers=viewer).json()["status"] == "open"
                assert samples == [server]
                online = True
                assert (
                    client.post(incident, json=preview, headers=owner).status_code
                    == 200
                )
                online = False
                observed = client.get(status, headers=viewer).json()
                assert (
                    observed["status"] == "acknowledged"
                    and observed["revision"] == preview["revision"] + 1
                )
                assert "acknowledged_by" not in observed and "actor" not in observed
                assert (
                    client.get(
                        status.replace(str(tenant), str(other)), headers=viewer
                    ).status_code
                    == 403
                )
                assert (
                    client.post(root + "/auth/logout", headers=owner).status_code == 200
                )
                assert client.post(window_path, json=window, headers=owner).status_code == 401
                assert client.get(status, headers=owner).status_code == 401
                assert client.get(retirement_state, headers=owner).status_code == 401
                assert client.get(retirement_state, headers=viewer).json() == dict(
                    proposal,
                    retired=False,
                    audit_id=None,
                    revision=observed["revision"],
                )
                assert client.get(status, headers=viewer).json() == observed
                assert (
                    client.post(root + "/auth/logout", headers=viewer).status_code
                    == 200
                )
                assert client.get(status, headers=viewer).status_code == 401
                assert client.get(retirement_state, headers=viewer).status_code == 401
            with sessions() as session:
                ack = session.scalars(
                    select(storage.Audit).filter_by(action="acknowledge")
                ).one()
                assert (
                    ack.actor == manager
                    and str(ack.reference) == preview["incident_id"]
                )
                assert not session.scalars(select(storage.Equipment)).one().retired
                assert samples == [server]
        finally:
            db.dispose()
    print(
        "Hardware reader, manager, licence withdrawal, offline write refusal, status and separate sign-out passed"
    )


if __name__ == "__main__":
    run()
