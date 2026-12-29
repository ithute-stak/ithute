"""Isolated synthetic developer identities and credentials, loopback PostgreSQL only."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import os, time
from uuid import uuid4
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import sessionmaker
from ithute_shared import ProductSession
from ithute_developer import create_app
from ithute_developer.storage import initialize, Account, AuditLog, ApiKey, Request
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
            {"developer.review", "developer.step_up", "platform.owner"}
            if token == "owner"
            else {"developer.request", "developer.keys", "developer.read"}
        )
        return ProductSession(
            "developer",
            str(owner if token == "owner" else user),
            str(other if token == "other" else tenant),
            frozenset(rights),
            int(time.time()) + 180,
        )

    policy = Entitlement(tenant, user, "email", True, True, frozenset({"mail.read"}), 1)
    service = Developer(sessions, lambda *_: policy, lambda *_: None)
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
    print("Developer request, approval, quota, isolation and revocation races passed")


if __name__ == "__main__":
    run()
