"""Exercise real local Operations sign-in and incident recovery on loopback only."""

from secrets import token_urlsafe
from time import time
from uuid import uuid4


def exercise(secured):
    import pyotp
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from sqlalchemy.orm import sessionmaker

    from ithute_operations import create_app, storage
    from ithute_operations.service import Observation, Operations, Policy, now
    from ithute_shared.licensing import ProductLicenses, Subscription
    from ithute_shared.login import ProductLogin, initialize
    from ithute_shared.security import ProductSecurity, initialize as install_security
    from .rehearse import disposable, snapshot

    tenant, other, operator = uuid4(), uuid4(), uuid4()
    product = "operations"
    root = "/api/v1/operations"
    base = f"{root}/tenants/{tenant}"
    review = base + "/incident-review"
    host = "fixture.example.invalid"
    policy = Policy(
        backup_max_age_seconds=3600,
        backup_offsite_max_age_seconds=3600,
        backup_require_offsite=False,
        operations_slo_target=0.99,
    )
    observations = []

    def observe(org, server):
        assert org == tenant
        observations.append(server)
        stamp = now()
        return Observation(
            tenant_id=org,
            server_id=server,
            observed_at=stamp,
            cpu=21,
            memory=27,
            disks=[99],
            docker_installed=True,
            docker_reachable=True,
            backup_finished=stamp,
            backup_success=True,
            repository_healthy=True,
            applications={"fixture": "ok"},
        )

    def connect(engine, login, active=True):
        api = create_app(
            verify=login, service=Operations(sessionmaker(engine), observe, policy)
        )
        ProductLicenses(
            product,
            {"solo": {product: ["monitor"]}},
            [
                Subscription(
                    str(tenant),
                    "solo",
                    "active" if active else "canceled",
                    0,
                    int(time()) + 900,
                )
            ],
            required={"operations.read": "monitor", "operations.manage": "monitor"},
        ).install(api)
        return TestClient(api, follow_redirects=False)

    with disposable() as (fresh, run):
        original = fresh("ops_source")
        restored = fresh("ops_restore")
        auth = fresh("ops_auth")
        try:
            storage.initialize(original)
            with sessionmaker(original).begin() as db:
                db.add_all(storage.Account(tenant_id=t) for t in (tenant, other))
            # Keep credentials and factors entirely outside the snapshot.
            initialize(auth, product)
            factor = None
            seed = pyotp.random_base32()
            if secured:
                install_security(auth, product)
                factor = ProductSecurity(product, auth, secret=lambda *_: seed)
            login = ProductLogin(product, auth, security=factor)
            password = token_urlsafe(24)
            rights = ["operations.read", "operations.manage", "operations.collect"]
            login.provision(
                str(tenant), str(operator), "manager", rights, password=password
            )
            if factor:
                factor.enroll(str(tenant), str(operator), "fixture")
            payload = dict(tenant=str(tenant), username="manager", password=password)
            with connect(original, login) as client:
                assert client.get(root + "/auth/methods").json()["security"] is secured
                if factor:
                    assert (
                        client.post(root + "/auth/login", json=payload).status_code
                        == 401
                    )
                    payload["code"] = pyotp.TOTP(seed).now()
                result = client.post(root + "/auth/login", json=payload)
                assert result.status_code == 200
                headers = {"Authorization": "Bearer " + result.json()["token"]}
                client.headers.update(headers)
                session = client.get(root + "/session").json()
                assert session["subject"] == str(operator) and session["tenant"] == str(
                    tenant
                )
                assert session["product"] == product and set(
                    session["permissions"]
                ) == set(rights)
                registered = client.post(
                    base + "/servers", json={"name": "Fixture", "hostname": host}
                )
                assert registered.status_code == 201
                server = base + "/servers/" + registered.json()["id"]
                assert client.post(server + "/refresh").status_code == 200
                (alert,) = client.get(review, params={"hostname": host}).json()
                status = server + "/incidents/" + alert["incident_id"] + "/status"
                initial = client.get(status).json()
                assert initial["status"] == "open" and initial["revision"] == 1
                with connect(original, login, active=False) as denied:
                    assert denied.get(status, headers=headers).status_code == 403
                    assert (
                        denied.post(review, headers=headers, json=alert).status_code
                        == 403
                    )
                # Discard the receipt to simulate losing the response after commit.
                assert client.post(review, json=alert).status_code == 200
                expected = dict(initial, status="acknowledged", revision=2)
                assert client.get(status).json() == expected
                assert client.get(review, params={"hostname": host}).json() == []
                assert (
                    client.get(status.replace(str(tenant), str(other))).status_code
                    == 403
                )
                assert client.post(review, json=alert).status_code == 409
            with sessionmaker(original)() as db:
                event = db.scalars(
                    select(storage.Audit).filter_by(action="incident.acknowledge")
                ).one()
                assert (
                    event.actor == operator
                    and str(event.reference) == alert["incident_id"]
                )
            before = snapshot(original)
            assert before and all(schema == "operations" for schema, _ in before)
            run("pg_dump", "-Fc", "--schema=operations", "-f", "ops.dump", "ops_source")
            run(
                "pg_restore",
                "--exit-on-error",
                "--single-transaction",
                "-d",
                "ops_restore",
                "ops.dump",
            )
            with connect(restored, login) as client:
                client.headers.update(headers)
                assert client.get(status).json() == expected
                assert client.post(review, json=alert).status_code == 409
                assert client.post(root + "/auth/logout").status_code == 200
                assert client.get(status).status_code == 401
            assert before == snapshot(restored)
            assert len(observations) == 1
        finally:
            auth.dispose()
            original.dispose()
            restored.dispose()
    print(
        f"Operations local login, license, lost reply, restore and revocation passed (MFA={secured})"
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    for enabled in (False, True):
        exercise(enabled)
