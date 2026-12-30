"""Check lost Mail Operations replies with two independent local logins."""

from concurrent.futures import ThreadPoolExecutor
from secrets import token_urlsafe
from time import perf_counter, time
from unittest.mock import patch
from uuid import uuid4


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from sqlalchemy.orm import sessionmaker
    from ithute_mail_operations import create_app, storage
    from ithute_mail_operations.service import Operations, QueueSnapshot
    from ithute_shared.login import ProductLogin, initialize
    from ithute_shared.licensing import ProductLicenses, Subscription
    from .measure import summarize
    from .rehearse import disposable, elapsed

    product = "mail_operations"
    root = f"/api/v1/{product}"
    tenant, other, key, requester, reviewer = [uuid4() for _ in range(5)]
    path = f"{root}/tenants/{tenant}/queue/reviews"
    status = f"{path}/{key}/AB123/retry/status"
    data = dict(snapshot_id=str(key), queue_id="AB123", action="retry")
    reads = []

    def queue(org):
        assert org == tenant
        reads.append(org)
        if len(reads) > 3:
            raise AssertionError("Decision lookup consulted the queue")
        return QueueSnapshot(org, key, ("AB123",))

    def unused(*_):
        raise AssertionError("Unexpected external operation")

    with disposable() as (fresh, _):
        db = fresh("queue_login")
        try:
            storage.initialize(db)
            initialize(db, product)
            sessions = sessionmaker(db)
            with sessions.begin() as session:
                session.add_all(storage.Account(tenant_id=t) for t in (tenant, other))
            login = ProductLogin(product, db)
            service = Operations(
                sessions, unused, unused, unused, "unused.invalid", "unused.invalid", queue=queue
            )

            def app(features):
                api = create_app(verify=login, service=service)
                ProductLicenses(
                    product, {"local": {product: features}},
                    [Subscription(str(tenant), "local", "active", 0, int(time()) + 900)],
                    required={"mail.queue.read": "view", "mail.queue.approve": "decide"},
                ).install(api)
                return TestClient(api, follow_redirects=False)

            def authenticate(client, subject, rights):
                name = subject.hex + "@example.invalid"
                password = token_urlsafe(24)
                login.provision(str(tenant), str(subject), name, rights, password=password)
                result = client.post(
                    root + "/auth/login",
                    json=dict(tenant=str(tenant), username=name, password=password),
                )
                assert result.status_code == 200
                return {"Authorization": "Bearer " + result.json()["token"]}

            with app(["view", "decide"]) as client:
                first = authenticate(client, requester, ["mail.queue.read", "mail.queue.review"])
                second = authenticate(client, reviewer, ["mail.queue.read", "mail.queue.approve"])
                assert client.post(path + "/request", json=data, headers=first).status_code == 200
                assert client.get(path, headers=second).json() == [data]
                assert client.get(status, headers=second).json()["status"] == "pending"
                assert client.get(status, headers=first).status_code == 403
                assert client.get(status.replace(str(tenant), str(other)), headers=second).status_code == 403
                # Discard the decision response body. Only a subsequent GET can resolve it.
                assert client.post(
                    path + "/decision", json=dict(data, decision="approved"), headers=second
                ).status_code == 200
                assert len(reads) == 3
                for remaining in ("view", "decide"):
                    with app([remaining]) as restricted:
                        assert restricted.get(status, headers=second).status_code == 403
                assert client.post(root + "/auth/logout", headers=first).status_code == 200
                expected = dict(data, status="approved", dispatched=False, tenant_id=str(tenant))
                assert client.get(status, headers=second).json() == expected

                def observe(_):
                    start = perf_counter()
                    reply = client.get(status, headers=second)
                    duration = elapsed(start)
                    assert reply.status_code == 200 and reply.json() == expected
                    assert "no-store" in reply.headers["Cache-Control"]
                    return duration

                with ThreadPoolExecutor(max_workers=4) as pool:
                    measurements = list(pool.map(observe, range(40)))
                with patch("ithute_shared.login.time", return_value=int(time()) + login.ttl + 1):
                    assert client.get(status, headers=second).status_code == 401
                assert client.post(root + "/auth/logout", headers=second).status_code == 200
                assert client.get(status, headers=second).status_code == 401
            with sessions() as session:
                events = session.scalars(select(storage.Audit)).all()
                assert len(events) == 2 and len(reads) == 3
                assert {(e.action, e.actor) for e in events} == {
                    ("queue.review.retry", requester), ("queue.approved", reviewer)
                }
        finally:
            db.dispose()
    print("Queue local sign-in, two feature withdrawals, expiry and separate sign-out passed")
    print("Four concurrent readers of one reviewed snapshot", summarize(measurements))


if __name__ == "__main__":
    run()
