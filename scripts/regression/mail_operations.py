"""Disposable loopback PostgreSQL, synthetic tenants and no mail transport."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from dataclasses import replace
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
from ithute_mail_operations.service import Domain, Package, Operations, QueueSnapshot
from ithute_mail_operations.queue import DeliveryQueue
from ithute_mail_operations.storage import (
    initialize,
    Account,
    MailNode,
    PendingSync,
    QueueReview,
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

    reviewers = {name: uuid4() for name in ("first", "second", "reader")}

    async def verify(token):
        rights = {"mail.manage", "mail.read", "mail.queue.read", "mail.queue.review"}
        if token != "reader":
            rights.add("mail.queue.approve")
        return ProductSession(
            "mail_operations",
            str(reviewers.get(token, user)),
            str(tenant),
            frozenset(rights),
            int(time.time()) + 120,
        )

    def snapshot(org):
        assert org == tenant
        if unavailable:
            raise TimeoutError("synthetic queue outage")
        return current

    service = Operations(
        sessions,
        lambda *_: Domain(tenant, key, "example.invalid", "verified", True),
        lambda t: Package(t, True, 1, 6 * 1024**3),
        lambda p: "fixture-only",
        "gateway.invalid",
        "mail.example.invalid",
        queue=snapshot,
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

        unavailable = True
        assert client.get(prefix + "/queue").status_code == 503
        unavailable = False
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
        path = prefix + "/queue/reviews"
        original = current = QueueSnapshot(tenant, uuid4(), ("AB123*", "CD456"))
        receipt_url = path + f"/{original.id}/AB123/retry/receipt"
        data = dict(snapshot_id=str(current.id), queue_id="ab123", action="retry")
        assert client.post(path, json=data).json() == dict(
            status="pending", dispatched=False
        )

        def decide(token, decision="approved", **changes):
            return client.post(
                path + "/decision",
                json=dict(data, decision=decision, **changes),
                headers={"Authorization": f"Bearer {token}"},
            )

        reviewer = {"Authorization": "Bearer first"}
        assert client.get(path).json() == []
        assert client.get(path, headers=reviewer).json() == [
            dict(data, queue_id="AB123")
        ]
        # A damaged capture with an unrelated request actor cannot be decided,
        # even when the snapshot is current and reviewers have permission.
        with sessions.begin() as db:
            creation = db.scalars(select(Audit).filter_by(action="queue.review.retry")).one()
            original_actor, creation_id = creation.actor, creation.id
            creation.actor = uuid4()
        assert client.get(receipt_url).status_code == 409
        assert client.get(path, headers=reviewer).status_code == 409
        with ThreadPoolExecutor(2) as pool:
            conflicts = list(pool.map(decide, ("first", "second")))
        assert [reply.status_code for reply in conflicts] == [409, 409]
        with sessions.begin() as db:
            assert len(db.scalars(select(Audit)).all()) == 2
            db.get(Audit, creation_id).actor = original_actor
        print("Mail Operations conflicting queue requester blocked both decisions")
        assert decide("fixture").status_code == 403
        assert decide("reader").status_code == 403
        assert decide("first", queue_id="CD456").status_code == 404
        assert decide("first", action="delete").status_code == 409
        unavailable = True
        assert decide("first").status_code == 503
        unavailable = False
        for current, code in [
            (replace(original, tenant_id=other), 503),
            (replace(original, id=uuid4()), 409),
            (replace(original, deferred=("CD456",)), 409),
        ]:
            assert decide("first").status_code == code
            assert client.get(receipt_url).json()["status"] == "pending"
        current = original
        with sessions() as db:
            assert len(db.scalars(select(Audit)).all()) == 2
        barrier = Barrier(2)

        def approve(name):
            barrier.wait(timeout=10)
            return decide(name).json()

        approved = dict(status="approved", dispatched=False)
        with ThreadPoolExecutor(2) as pool:
            assert list(pool.map(approve, ["first", "second"])) == [approved] * 2
        assert client.get(path, headers=reviewer).json() == []
        status_url = path + f"/{original.id}/AB123/retry/status"
        unavailable = True
        with ThreadPoolExecutor(4) as pool:
            receipts = list(pool.map(lambda _: client.get(status_url, headers=reviewer), range(4)))
        assert all(r.status_code == 200 and r.json() == dict(
            data, queue_id="AB123", tenant_id=str(tenant), **approved,
        ) for r in receipts)
        assert client.get(receipt_url).json() == receipts[0].json()
        assert client.get(receipt_url, headers=reviewer).status_code == 404
        unavailable = False
        assert decide("first", "rejected").status_code == 409
        assert client.post(path, json=data).json() == approved

        # A damaged restore must not silently select the first decision.
        with sessions.begin() as db:
            duplicate = Audit(
                tenant_id=tenant,
                actor=reviewers["second"],
                action="queue.rejected",
                resource=f"{original.id}/AB123/retry",
            )
            db.add(duplicate)
            db.flush()
            duplicate_id = duplicate.id
        assert decide("first").status_code == 409
        assert client.get(status_url, headers=reviewer).status_code == 409
        assert client.get(receipt_url).status_code == 409
        print("Concurrent offline decision reads and damaged history refusal passed")
        assert decide("second", "rejected").status_code == 409
        assert client.post(path, json=data).status_code == 409
        with sessions.begin() as db:
            db.delete(db.get(Audit, duplicate_id))
        with sessions.begin() as db:
            event = db.scalars(select(Audit).filter_by(action="queue.approved")).one()
            request = db.get(QueueReview, (tenant, original.id, "AB123"))
            event_id, recorded_at = event.id, event.created_at
            event.created_at = request.created_at - timedelta(seconds=1)
        assert client.get(status_url, headers=reviewer).status_code == 409
        assert client.get(receipt_url).status_code == 409
        assert decide("first").status_code == 409
        with sessions.begin() as db:
            db.get(Audit, event_id).created_at = recorded_at
        assert decide("first").json() == approved

        # Deliberately separate from the approval API. No mail node is contacted.
        requests = []

        def simulate(path, method):
            requests.append((path, method))
            raise TimeoutError("unknown outcome")

        with sessions() as db:
            reviewed = db.scalars(select(QueueReview)).one()
            assert reviewed.actor == user and reviewed.action == "retry"
            try:
                DeliveryQueue(simulate).queue_retry(reviewed.queue_id)
            except TimeoutError:
                pass
            else:
                raise AssertionError("Expected a simulated timeout")
        assert requests == [("/queue/items/AB123", "POST")]
        assert decide("second").json() == approved
        data.update(queue_id="CD456", action="delete")
        assert client.post(path, json=data).status_code == 202
        assert decide("second", "rejected").json() == dict(
            status="rejected", dispatched=False
        )
        assert decide("first").status_code == 409
        assert len(requests) == 1

        current = QueueSnapshot(tenant, uuid4(), ("EFA52",))
        data = dict(snapshot_id=str(current.id), queue_id="EFA52", action="retry")
        barrier = Barrier(2)
        def submit(name):
            barrier.wait(timeout=10)
            return client.post(
                path + "/request", json=data, headers={"Authorization": f"Bearer {name}"},
            )
        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(submit, ("first", "second")))
        assert sorted(r.status_code for r in responses) == [200, 409]
        winner = "first" if responses[0].status_code == 200 else "second"
        assert next(r.json() for r in responses if r.status_code == 200) == dict(
            data, dispatched=False, status="pending", tenant_id=str(tenant),
        )
        receipt = f"{path}/{current.id}/EFA52/retry/receipt"
        for name in ("first", "second"):
            result = client.get(receipt, headers={"Authorization": f"Bearer {name}"})
            if name == winner:
                assert result.status_code == 200 and result.json() == dict(
                    data, dispatched=False, status="pending", tenant_id=str(tenant),
                )
            else:
                assert result.status_code == 404
        assert decide(winner).status_code == 403
        assert len(requests) == 1
        print("Queue request ownership, replay and separation passed without dispatch")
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
        events = db.scalars(select(Audit)).all()
        assert sorted(e.action for e in events) == [
            "mailbox.create",
            "queue.approved",
            "queue.rejected",
            "queue.review.delete",
            "queue.review.retry",
            "queue.review.retry",
        ]
        assert all(e.tenant_id == tenant for e in events)
        decision = next(e for e in events if e.action == "queue.approved")
        assert decision.actor in {reviewers["first"], reviewers["second"]}
        assert decision.resource == f"{original.id}/AB123/retry"
    print(
        "Mail Operations tenant scope, quota race, external routing and schema retention passed"
    )


if __name__ == "__main__":
    run()
