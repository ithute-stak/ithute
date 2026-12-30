"""Isolated synthetic developer identities and credentials, loopback PostgreSQL only."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import os, time
from uuid import UUID, uuid4
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import sessionmaker
from ithute_shared import ProductSession
from ithute_developer import create_app
from ithute_developer.storage import (
    initialize,
    Account,
    AuditLog,
    ApiKey,
    Request,
    Client,
    Subscription,
)
from ithute_developer.service import Developer, Entitlement, digest


def run():
    port = int(os.environ["PGPORT"])
    engine = create_engine(
        f"postgresql+psycopg://postgres@127.0.0.1:{port}/developer_tmp",
        hide_parameters=True,
    )
    initialize(engine)
    sessions = sessionmaker(engine)
    tenant, other, user, owner = [uuid4() for _ in range(4)]
    with sessions.begin() as db:
        db.add_all(Account(tenant_id=t) for t in (tenant, other))

    async def verify(token):
        rights = (
            {
                "developer.review",
                "developer.step_up",
                "platform.owner",
                "developer.clients",
            }
            if token in {"owner", "self", "other_owner", "low"}
            else {"developer.request", "developer.keys", "developer.read"}
        )
        if token == "low":
            rights.remove("developer.step_up")
        return ProductSession(
            "developer",
            str(owner if token in {"owner", "other_owner", "low"} else user),
            str(other if token in {"other", "other_owner"} else tenant),
            frozenset(rights),
            int(time.time()) + 180,
        )

    policy = Entitlement(tenant, user, "email", True, True, frozenset({"mail.read"}), 1)
    offline = False

    def entitlement(*_):
        if offline:
            raise TimeoutError("Synthetic service outage")
        return policy

    service = Developer(sessions, entitlement, lambda *_: None)
    root = f"/api/v1/developer/tenants/{tenant}"

    def race(fn, expected):
        barrier = Barrier(2)

        def worker(i):
            barrier.wait(timeout=10)
            return fn()

        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(worker, [0, 1]))
        assert sorted(r.status_code for r in responses) == expected
        return next(r for r in responses if r.status_code < 300)

    with TestClient(create_app(service=service, verify=verify)) as client:
        client.headers["Authorization"] = "Bearer user"
        request = race(
            lambda: client.post(
                root + "/requests",
                json=dict(
                    product="email", justification="Synthetic service integration"
                ),
            ),
            [201, 409],
        ).json()
        client.headers["Authorization"] = "Bearer owner"
        race(
            lambda: client.post(
                root + "/requests/" + request["id"] + "/decision",
                json=dict(decision="approved"),
            ),
            [200, 409],
        )
        with sessions() as db:
            assert db.scalar(select(ApiKey)) is None
        client.headers["Authorization"] = "Bearer user"
        issued = race(
            lambda: client.post(
                root + "/keys",
                json=dict(
                    name="Fixture",
                    product="email",
                    scopes=["mail.read"],
                    expires_in_days=1,
                ),
            ),
            [201, 409],
        ).json()
        key = issued["key"]
        assert service.authenticate(key, tenant, "email", "mail.read") == user
        assert key not in client.get(root + "/keys").text
        path = root + "/keys/" + issued["id"]
        assert (
            client.delete(
                path.replace(str(tenant), str(other)),
                headers={"Authorization": "Bearer other"},
            ).status_code
            == 404
        )
        race(lambda: client.delete(path), [204, 204])
    try:
        initialize(engine)
    except ProgrammingError as exc:
        assert exc.orig.sqlstate == "42P06"
    else:
        raise AssertionError("Existing schema accepted")
    with sessions() as db:
        row = db.scalars(select(ApiKey)).one()
        assert row.revoked_at is not None and row.key_hash == digest(key)
        assert db.scalars(select(Request)).one().status == "approved"
        actions = list(db.scalars(select(AuditLog.action)))
        assert all(
            actions.count(a) == 1
            for a in (
                "access.request",
                "access.approved",
                "api_key.create",
                "api_key.revoke",
            )
        )
    policy = Entitlement(
        tenant, user, "billing", True, True, frozenset({"billing.read"}), 1
    )
    with TestClient(create_app(service=service, verify=verify)) as client:
        client.headers["Authorization"] = "Bearer user"
        created = client.post(
            root + "/requests",
            json=dict(product="billing", justification="Synthetic standalone review"),
        )
        assert created.status_code == 201
        request_id = UUID(created.json()["id"])
        pending = root + "/reviews/pending"
        decision = root + "/reviews/decision"
        payload = dict(
            request_id=str(request_id),
            owner_user_id=str(user),
            requested_product="billing",
            decision="approved",
        )
        for token in ("user", "low"):
            client.headers["Authorization"] = "Bearer " + token
            assert client.get(pending).status_code == 403
            assert client.post(decision, json=payload).status_code == 403
        client.headers["Authorization"] = "Bearer self"
        assert client.get(pending).json()["items"] == []
        assert client.post(decision, json=payload).status_code == 403
        client.headers["Authorization"] = "Bearer other_owner"
        assert (
            client.get(pending.replace(str(tenant), str(other))).json()["items"] == []
        )
        assert (
            client.post(
                decision.replace(str(tenant), str(other)), json=payload
            ).status_code
            == 404
        )
        client.headers["Authorization"] = "Bearer owner"
        reply = client.get(pending)
        assert "no-store" in reply.headers["cache-control"]
        assert reply.json() == dict(
            more=False,
            items=[
                dict(
                    id=str(request_id),
                    tenant_id=str(tenant),
                    owner_user_id=str(user),
                    requested_product="billing",
                    justification="Synthetic standalone review",
                )
            ],
        )
        for change in (
            dict(requested_product="email"),
            dict(owner_user_id=str(uuid4())),
        ):
            assert client.post(decision, json=payload | change).status_code == 409
        assert (
            client.post(decision, json=payload | dict(tenant_id=str(other))).status_code
            == 422
        )
        offline = True
        assert client.post(decision, json=payload).status_code == 503
        assert client.get(pending).json() == reply.json()
        with sessions() as db:
            assert (
                db.scalars(
                    select(AuditLog.action).where(
                        AuditLog.resource_id == str(request_id)
                    )
                ).one()
                == "access.request"
            )
        offline = False
        outcome = race(lambda: client.post(decision, json=payload), [200, 409])
        assert outcome.json() == dict(status="approved", request_id=str(request_id))
        assert (
            client.post(decision, json=payload | dict(decision="rejected")).status_code
            == 409
        )
        assert client.get(pending).json()["items"] == []
    with sessions() as db:
        record = db.scalars(
            select(AuditLog).where(
                AuditLog.resource_id == str(request_id),
                AuditLog.action != "access.request",
            )
        ).one()
        assert record.action == "access.approved" and record.actor_user_id == owner
        assert db.get(Request, request_id).reviewer == owner
        assert db.scalars(select(ApiKey)).one().revoked_at is not None
    print(
        "Independent Developer review scope, outage, audit and decision replay passed"
    )
    with TestClient(create_app(service=service, verify=verify)) as client:
        client.headers["Authorization"] = "Bearer owner"
        preview = root + "/clients/approval?request_id=" + str(request_id)
        path = root + "/clients/registration"
        data = dict(client.get(preview).json(), client_id="local.app", name="Fixture")
        assert data["scopes"] == ["billing.read"]
        offline = True
        assert client.get(preview).status_code == 503
        assert client.post(path, json=data).status_code == 503
        offline = False
        result = race(lambda: client.post(path, json=data), [200, 200])
        receipt = result.json()
        assert receipt == dict(data, id=receipt["id"], credential_issued=False)
        assert client.post(path, json=dict(data, name="Changed")).status_code == 409
        assert client.post(path, json=data).json() == receipt
        client.headers["Authorization"] = "Bearer other_owner"
        assert client.get(preview.replace(str(tenant), str(other))).status_code == 404
    with sessions() as db:
        row = db.scalars(select(Client)).one()
        assert str(row.id) == receipt["id"] and row.owner_user_id == user
        event = db.scalars(
            select(AuditLog).where(AuditLog.resource_id == str(row.id))
        ).one()
        assert (
            event.actor_user_id == owner
            and event.action == f"client.register.{request_id}"
        )
        assert db.scalars(select(ApiKey)).one().revoked_at is not None
        assert db.scalar(select(Subscription)) is None
    print(
        "Developer scoped client race and entitlement outage passed without issuing credentials"
    )
    with TestClient(create_app(service=service, verify=verify)) as client:
        client.headers["Authorization"] = "Bearer owner"
        path = root + "/clients/status?client_id=local.app"
        save = root + "/clients/disable"
        offline = True
        snapshot = client.get(path).json()
        selection = {
            k: snapshot[k]
            for k in (
                "tenant_id",
                "owner_user_id",
                "requested_product",
                "id",
                "client_id",
                "review",
            )
        }
        assert snapshot["active"] and snapshot["webhooks"] == 0
        client.headers["Authorization"] = "Bearer other_owner"
        assert client.get(path.replace(str(tenant), str(other))).status_code == 404
        client.headers["Authorization"] = "Bearer owner"
        # The disposable store forces a late audit failure. No client or hook
        # may remain disabled until all event rows can be recorded together.
        with sessions.begin() as db:
            row = db.scalars(select(Client)).one()
            db.add(
                Subscription(
                    tenant_id=tenant,
                    owner_user_id=user,
                    product=row.product,
                    client=row.id,
                    event="fixture",
                    target="https://test.invalid/event",
                    reference_id=uuid4(),
                    active=True,
                )
            )
            db.execute(
                text(
                    "ALTER TABLE developer.audit ADD CONSTRAINT fail_disabled_fixture CHECK(action <> 'client.disable')"
                )
            )
        assert client.post(save, json=selection).status_code == 409
        current = client.get(path).json()
        assert current["active_webhooks"] == 1 and current["webhooks"] == 1
        selection["review"] = current["review"]
        assert client.post(save, json=selection).status_code == 409
        assert client.get(path).json() == current
        with sessions.begin() as db:
            assert (
                db.scalar(select(AuditLog).where(AuditLog.action == "webhook.disable"))
                is None
            )
            db.execute(
                text(
                    "ALTER TABLE developer.audit DROP CONSTRAINT fail_disabled_fixture"
                )
            )
        result = race(lambda: client.post(save, json=selection), [200, 409])
        assert result.json() == dict(selection, active=False, disabled_webhooks=1)
        assert client.post(save, json=selection).status_code == 409
        assert client.get(path).json()["active"] is False
        with sessions() as db:
            assert not db.scalars(select(Subscription)).one().active
            assert (
                db.scalars(select(AuditLog).where(AuditLog.action == "webhook.disable"))
                .one()
                .actor_user_id
                == owner
            )
            events = db.scalars(
                select(AuditLog).where(AuditLog.action == "client.disable")
            ).all()
            assert (
                len(events) == 1
                and events[0].actor_user_id == owner
                and events[0].resource_id == snapshot["id"]
            )
            assert (
                not db.scalar(select(Client)).active
                and db.scalars(select(ApiKey)).one().revoked_at is not None
            )
    print(
        "Developer reviewed disable passed competing writes, policy outage and lost reply reconciliation"
    )
    print("Developer request, approval, quota, isolation and revocation races passed")


if __name__ == "__main__":
    run()
