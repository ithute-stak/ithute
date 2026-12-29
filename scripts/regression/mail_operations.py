"""Disposable loopback PostgreSQL, synthetic tenants and no mail transport."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
import os
import time
from uuid import uuid4
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import sessionmaker
from ithute_shared import ProductSession
from ithute_mail_operations import create_app
from ithute_mail_operations.addresses import utcnow
from ithute_mail_operations.service import Domain, Package, Operations
from ithute_mail_operations.storage import (
    initialize,
    Account,
    MailNode,
    PendingSync,
    Audit,
    Mailbox,
)


def run():
    port = int(os.environ["PGPORT"])
    engine = create_engine(
        f"postgresql+psycopg://postgres@127.0.0.1:{port}/mail_operations_tmp",
        hide_parameters=True,
    )
    initialize(engine)
    sessions = sessionmaker(engine)
    tenant, user, other, key, node = [uuid4() for _ in range(5)]
    with sessions.begin() as db:
        db.add_all(Account(tenant_id=t) for t in (tenant, other))
        db.flush()
        db.add(
            MailNode(
                id=node,
                tenant_id=other,
                hostname="external.invalid",
                role="combined",
                status="active",
                smtp_ready=True,
                imap_ready=True,
                tls_ready=True,
                backup_ready=True,
                last_heartbeat_at=utcnow(),
            )
        )

    async def verify(token):
        return ProductSession(
            "mail_operations",
            str(user),
            str(tenant),
            frozenset({"mail.manage", "mail.read"}),
            int(time.time()) + 120,
        )

    service = Operations(
        sessions,
        lambda *_: Domain(tenant, key, "example.invalid", "verified", True),
        lambda t: Package(t, True, 1, 6 * 1024**3),
        lambda p: "fixture-only",
        "gateway.invalid",
        "mail.example.invalid",
    )
    prefix = f"/api/v1/mail_operations/tenants/{tenant}"
    with TestClient(create_app(service=service, verify=verify)) as client:
        client.headers["Authorization"] = "Bearer fixture"

        def create(name):
            return client.post(
                prefix + "/mailboxes",
                json=dict(
                    domain_id=str(key),
                    local_part=name,
                    password="Dummy-Password-41",
                    storage_type="external",
                    mail_node_id=str(node),
                ),
            ).status_code

        assert create("cross") == 409
        with sessions.begin() as db:
            db.get(MailNode, node).tenant_id = tenant
        barrier = Barrier(2)

        def worker(name):
            barrier.wait(timeout=10)
            return create(name)

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(worker, ["one", "two"])) == [201, 409]
        url = prefix + f"/domains/{key}/routing-preview"
        assert list(client.get(url).json()["routes"]["transport"].values()) == [
            "smtp:[external.invalid]:25"
        ]
        assert client.get(prefix + "/nodes/health").json()["status"] == "healthy"
        with sessions.begin() as db:
            db.get(MailNode, node).last_heartbeat_at = utcnow() - timedelta(hours=1)
        assert client.get(url).status_code == 409
        assert client.get(prefix + "/nodes/health").json()["status"] == "critical"
    try:
        initialize(engine)
    except ProgrammingError as exc:
        assert exc.orig.sqlstate == "42P06"
    else:
        raise AssertionError("Existing schema accepted")
    with sessions() as db:
        assert (
            db.scalars(select(Mailbox)).one().id
            == db.scalars(select(PendingSync)).one().mailbox_id
        )
        assert db.scalars(select(Audit)).one().action == "mailbox.create"
    print(
        "Mail Operations tenant scope, quota race, external routing and schema retention passed"
    )


if __name__ == "__main__":
    run()
