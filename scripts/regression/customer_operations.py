"""Only a fresh loopback PostgreSQL database. No outbound services."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import os
import time
from uuid import uuid4
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import sessionmaker
from ithute_shared import ProductSession
from ithute_customer_operations import create_app
from ithute_customer_operations.storage import (
    initialize,
    Account,
    CustomerProfile,
    AuditLog,
    TrialRequest,
    SupportTicket,
    Notification,
)
from ithute_customer_operations.service import Customers, Plan


def run():
    port = int(os.environ["PGPORT"])
    engine = create_engine(
        f"postgresql+psycopg://postgres@127.0.0.1:{port}/customer_operations_tmp",
        hide_parameters=True,
    )
    initialize(engine)
    sessions = sessionmaker(engine)
    tenant, other, user, owner = [uuid4() for _ in range(4)]
    with sessions.begin() as db:
        db.add_all(Account(tenant_id=t) for t in (tenant, other))

    alternate = uuid4()

    async def verify(token):
        staff = token not in ("customer", "second_customer")
        rights = (
            {"customer.read", "platform.owner"}
            if staff
            else {"customer.read", "customer.apply", "billing.manage"}
        )
        return ProductSession(
            "customer_operations",
            str(alternate if token == "alternate" else owner if staff else user),
            str(
                other if token in ("other", "second_customer", "alternate") else tenant
            ),
            frozenset(rights),
            int(time.time()) + 120,
        )

    offline = False

    def plan(t, c):
        if offline:
            raise TimeoutError("Synthetic plan service outage")
        return Plan(t, c, True, False)

    service = Customers(
        sessions,
        plan,
        lambda *_: None,
        lambda *_: False,
    )
    root = f"/api/v1/customer_operations/tenants/{tenant}"

    def race(fn):
        barrier = Barrier(2)

        def worker(i):
            barrier.wait(timeout=10)
            return fn(i).status_code

        with ThreadPoolExecutor(2) as pool:
            return sorted(pool.map(worker, [0, 1]))

    with TestClient(create_app(service=service, verify=verify)) as client:
        client.headers["Authorization"] = "Bearer customer"
        assert race(
            lambda i: client.post(
                root + "/application",
                json=dict(
                    company_name="Synthetic", plan_code="test", terms_accepted=True
                ),
            )
        ) == [201, 409]
        assert (
            client.patch(
                root + "/profile", json={"tax_number": "fixture", "country": "Botswana"}
            ).status_code
            == 200
        )
        edits = [{"phone": "sample"}, {"city": "Gaborone"}]
        assert race(lambda i: client.patch(root + "/profile", json=edits[i])) == [
            200,
            200,
        ]
        ticket = client.post(
            root + "/tickets",
            json={"subject": "Sample", "description": "Synthetic support issue"},
        ).json()
        path = root + "/tickets/" + ticket["id"]
        client.headers["Authorization"] = "Bearer other"
        assert (
            client.patch(
                path.replace(str(tenant), str(other)), json={"status": "resolved"}
            ).status_code
            == 404
        )
        client.headers["Authorization"] = "Bearer owner"
        assert race(
            lambda i: client.put(
                root + "/application/decision", json={"status": "approved"}
            )
        ) == [200, 200]
    try:
        initialize(engine)
    except ProgrammingError as exc:
        assert exc.orig.sqlstate == "42P06"
    else:
        raise AssertionError("Existing schema accepted")
    with sessions() as db:
        row = db.scalars(select(CustomerProfile)).one()
        assert (row.phone, row.city, row.country, row.tax_number) == (
            "sample",
            "Gaborone",
            "Botswana",
            "fixture",
        )
        assert db.scalars(select(TrialRequest)).one().period_days == 14
        assert db.scalars(select(SupportTicket)).one().status.value == "open"
        assert len(list(db.scalars(select(Notification)))) == 2
        actions = list(db.scalars(select(AuditLog.action)))
        assert (
            actions.count("customer.application.approved")
            == actions.count("customer.application.create")
            == 1
        )
    # A different tenant exercises the reviewed POST path from pending state.
    with TestClient(create_app(service=service, verify=verify)) as client:
        root = f"/api/v1/customer_operations/tenants/{other}"
        client.headers["Authorization"] = "Bearer second_customer"
        assert (
            client.post(
                root + "/application",
                json=dict(
                    company_name="Another", plan_code="test", terms_accepted=True
                ),
            ).status_code
            == 201
        )
        client.headers["Authorization"] = "Bearer other"
        review = root + "/application/review"
        decision = dict(client.get(review).json(), status="approved")
        assert decision["trial_days"] == 14
        offline = True
        assert client.get(review).json()["trial_days"] is None
        assert client.post(review, json=decision).status_code == 503
        with sessions() as db:
            assert (
                db.scalar(select(TrialRequest).where(TrialRequest.tenant_id == other))
                is None
            )
            assert (
                "customer.application.approved"
                not in db.scalars(
                    select(AuditLog.action).where(AuditLog.tenant_id == other)
                ).all()
            )
        offline = False
        assert race(lambda i: client.post(review, json=decision)) == [200, 200]
        assert client.get(review).json()["status"] == "approved"
        offline = True

        def replay(index):
            actor = "other" if index == 0 else "alternate"
            return client.post(
                review, json=decision, headers={"Authorization": "Bearer " + actor}
            )

        assert race(replay) == [200, 409]
        assert replay(0).status_code == 200
        assert replay(1).status_code == 409
        assert client.get(
            review + "/status", headers={"Authorization": "Bearer alternate"}
        ).json() == dict(decision, reviewed_by_me=False)
        for _ in range(2):
            observed = client.get(review + "/status")
            assert (
                observed.status_code == 200
                and "no-store" in observed.headers["cache-control"]
            )
            assert observed.json() == dict(decision, reviewed_by_me=True)
        with sessions() as db:
            notices = db.scalars(
                select(Notification).where(
                    Notification.tenant_id == other,
                    Notification.title == "Application reviewed",
                )
            ).all()
            assert len(notices) == 1
        print(
            "Customer decision status matched after a lost reply with plan offline and one notification"
        )

    with sessions() as db:
        for org in (tenant, other):
            trial = db.scalars(
                select(TrialRequest).where(TrialRequest.tenant_id == org)
            ).one()
            assert trial.period_days == 14
            assert (
                list(
                    db.scalars(select(AuditLog.action).where(AuditLog.tenant_id == org))
                ).count("customer.application.approved")
                == 1
            )
    print("Customer Operations reviewed decision race and provider outage passed")
    print(
        "Customer Operations profile retention, ticket isolation and concurrent approvals passed"
    )


if __name__ == "__main__":
    run()
