"""Exercise ownership uniqueness and tenant locks on a disposable loopback database."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import os
import time
from types import SimpleNamespace
from uuid import UUID, uuid4
from dataclasses import replace
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import sessionmaker
from ithute_shared import ProductSession
from ithute_domains import create_app
from ithute_domains.service import Domains, Package, RegistrarReceipt, reconcile_order
from ithute_domains.storage import initialize, Account, Domain, Audit, DomainOrder


def run():
    port = int(os.environ["PGPORT"])
    engine = create_engine(
        f"postgresql+psycopg://postgres@127.0.0.1:{port}/domains_tmp",
        hide_parameters=True,
    )
    initialize(engine)
    sessions = sessionmaker(engine)
    tenants = [uuid4() for _ in range(3)]
    user = uuid4()
    with sessions.begin() as db:
        db.add_all(Account(tenant_id=t) for t in tenants)

    async def verify(token):
        return ProductSession(
            "domains",
            str(user),
            token,
            frozenset({"dns.manage", "dns.read"}),
            int(time.time()) + 120,
        )

    def package(tenant):
        if unavailable:
            raise ConnectionError("synthetic package outage")
        return Package(tenant, True, 1, 1)

    records = {}

    def resolve(name):
        if name not in records:
            raise TimeoutError("synthetic authoritative lookup")
        return records[name]

    service = Domains(sessions, package, resolve, "mail.example.invalid")
    with TestClient(create_app(service=service, verify=verify)) as client:

        def race(requests):
            barrier = Barrier(2)

            def claim(pair):
                tenant, name = pair
                barrier.wait(timeout=10)
                return client.post(
                    f"/api/v1/domains/tenants/{tenant}/claims",
                    json={"name": name},
                    headers={"Authorization": f"Bearer {tenant}"},
                ).status_code

            with ThreadPoolExecutor(2) as pool:
                return sorted(pool.map(claim, requests))

        unavailable = True
        assert (
            client.post(
                f"/api/v1/domains/tenants/{tenants[0]}/claims",
                json={"name": "attempt.invalid"},
                headers={"Authorization": f"Bearer {tenants[0]}"},
            ).status_code
            == 503
        )
        with sessions() as db:
            assert db.scalar(select(Domain)) is None
            assert db.scalar(select(Audit)) is None
        unavailable = False
        assert race(
            [(tenants[0], "example.invalid"), (tenants[1], "Example.Invalid.")]
        ) == [201, 409]
        assert race([(tenants[2], "one.invalid"), (tenants[2], "two.invalid")]) == [
            201,
            402,
        ]
    try:
        initialize(engine)
    except ProgrammingError as exc:
        assert exc.orig.sqlstate == "42P06"
    else:
        raise AssertionError("Existing schema accepted")
    with sessions() as db:
        assert (
            len(db.scalars(select(Domain)).all())
            == len(db.scalars(select(Audit)).all())
            == 2
        )
    with sessions() as db:
        claimed = set(db.scalars(select(Domain.tenant_id)))
    (tenant,) = set(tenants) - claimed
    prefix = f"/api/v1/domains/tenants/{tenant}"
    with TestClient(create_app(service=service, verify=verify)) as client:
        client.headers["Authorization"] = f"Bearer {tenant}"
        orders = prefix + "/orders"
        request = {"domain_name": "disposable.invalid"}
        result = client.post(orders, json=request)
        assert result.status_code == 202 and result.json()["status"] == "pending"
        assert client.post(orders, json=request).status_code == 409
        receipt = RegistrarReceipt(
            tenant,
            UUID(result.json()["id"]),
            "disposable.invalid",
            "register",
            1,
            "fixture",
            "sample-1",
            "processing",
        )
        operator = SimpleNamespace(id=uuid4())

        def apply(item):
            with sessions.begin() as db:
                return reconcile_order(db, tenant, operator, item)["status"]

        def refuse(code, **changes):
            try:
                apply(replace(receipt, **changes))
            except HTTPException as exc:
                assert exc.status_code == code
            else:
                raise AssertionError("Accepted mismatched or stale receipt")

        def altered(change):
            with sessions() as db:
                order = db.get(DomainOrder, receipt.order_id)
                events = db.scalars(select(Audit).filter_by(resource=order.id)).all()
                change(db, order, events)
                db.flush()
                try:
                    reconcile_order(db, tenant, operator, receipt)
                except HTTPException as exc:
                    assert exc.status_code == 409
                else:
                    raise AssertionError("Incomplete registrar history accepted")
                db.rollback()

        altered(lambda db, row, events: setattr(events[0], "actor", uuid4()))
        altered(lambda db, row, events: setattr(events[0], "details", {}))
        altered(
            lambda db, row, events: setattr(row, "provider_order_id", receipt.reference)
        )
        refuse(404, tenant_id=tenants[2])
        refuse(422, years=True)
        refuse(409, domain_name="other.invalid")
        refuse(409, operation="renew")
        refuse(422, reference="bad reference")
        with sessions() as db:
            assert (
                reconcile_order(db, tenant, operator, receipt)["status"] == "processing"
            )
            db.rollback()
        assert client.get(orders).json()[0]["status"] == "pending"
        with sessions() as db:
            terminal_receipt = replace(receipt, status="failed")
            for _ in range(2):
                assert (
                    reconcile_order(db, tenant, operator, terminal_receipt)["status"]
                    == "failed"
                )
            db.rollback()
        for _ in range(2):
            assert apply(receipt) == "processing"
        altered(lambda db, row, events: setattr(row, "provider_order_id", None))
        altered(lambda db, row, events: setattr(row, "response_json", "{}"))
        refuse(409, reference="sample-2")
        receipt = replace(receipt, status="completed")
        with ThreadPoolExecutor(2) as pool:
            assert list(pool.map(apply, [receipt] * 2)) == ["completed"] * 2

        def terminal(events):
            return next(e for e in events if e.details.get("status") == "completed")

        def duplicate(db, row, events):
            event = terminal(events)
            db.add(
                Audit(
                    tenant_id=tenant,
                    resource=row.id,
                    actor=event.actor,
                    action=event.action,
                    details=event.details,
                )
            )

        altered(lambda db, row, events: db.delete(terminal(events)))
        altered(
            lambda db, row, events: setattr(terminal(events), "tenant_id", tenants[2])
        )
        altered(
            lambda db, row, events: setattr(
                terminal(events), "details", {"status": "completed"}
            )
        )
        altered(duplicate)
        altered(
            lambda db, row, events: db.delete(
                next(e for e in events if e.details.get("status") == "processing")
            )
        )
        # Legacy receipts remain readable and do not acquire new audit events.
        with sessions() as db:
            events = db.scalars(
                select(Audit).filter_by(resource=receipt.order_id)
            ).all()
            for event in events:
                if event.action == "domain.order.status":
                    event.details = {
                        k: v for k, v in event.details.items() if k != "previous_status"
                    }
            db.flush()
            assert (
                reconcile_order(db, tenant, operator, receipt)["status"] == "completed"
            )
            assert not db.new
            db.rollback()
        refuse(409, status="failed")
        assert client.get(orders).json()[0]["status"] == "completed"
        review = prefix + "/order-review"
        query = {"name": receipt.domain_name}
        before_claim = client.get(review, params=query).json()
        assert before_claim["claim"] is None and before_claim["draft"] is None
        assert before_claim["total"] == 1
        assert before_claim["items"][0]["id"] == str(receipt.order_id)
        assert before_claim["items"][0]["status"] == "completed"
        assert not {"provider_order_id", "response", "created_by_user_id"} & before_claim["items"][0].keys()
        assert client.get(prefix + "/claims").json() == []
        result = client.post(prefix + "/claims", json={"name": receipt.domain_name})
        assert result.status_code == 201
        claim = result.json()
        path = prefix + "/claims/" + claim["id"]
        assert not client.post(path + "/verify").json()["verified"]
        assert client.get(path + "/zone").status_code == 409
        records[claim["verification_record_name"]] = [claim["verification_value"]]
        assert client.post(path + "/verify").json()["verified"]
        assert client.post(path + "/verify").status_code == 409
        assert client.get(path + "/zone").json()["published"] is False
        sample = dict(
            name="www", type="A", contents=["192.0.2.10"], ttl=300, expected_revision=0
        )
        seeded = client.put(path + "/zone", json=sample)
        assert seeded.status_code == 200, seeded.text
        url = prefix + "/draft-ttl"
        listing = client.get(url)
        assert sample["contents"][0] not in listing.text
        (record,) = listing.json()["items"]
        assert record["revision"] == 1 and record["ttl"] == 300
        request_ttl = dict(record, previous=300, ttl=600)
        unavailable = True
        offline = client.get(review, params=query)
        assert offline.status_code == 200
        assert sample["contents"][0] not in offline.text
        assert claim["verification_value"] not in offline.text
        assert offline.json()["draft"] == dict(revision=1, published=False, count=1)
        assert client.post(url, json=request_ttl).status_code == 503
        unavailable = False
        assert client.get(path + "/zone").json() == seeded.json()
        ready = Barrier(2)

        def competing(seconds):
            ready.wait(timeout=10)
            return client.post(url, json=dict(request_ttl, ttl=seconds))

        def observe(_):
            result = client.get(review, params=query)
            assert result.status_code == 200
            state = result.json()
            assert state["items"] == before_claim["items"]
            revision = state["claim"]["revision"]
            assert revision in (1, 2)
            assert state["draft"] == dict(revision=revision, published=False, count=1)
            return revision

        with ThreadPoolExecutor(6) as pool:
            readers = [pool.submit(observe, i) for i in range(4)]
            outcomes = list(pool.map(competing, (600, 900)))
            for reader in readers:
                reader.result()
        assert sorted(r.status_code for r in outcomes) == [200, 409]
        winner = next(r.json() for r in outcomes if r.status_code == 200)
        assert winner["ttl"] in (600, 900) and winner["previous"] == 300
        assert winner["published"] is False and winner["revision"] == 2
        assert client.post(url, json=request_ttl).status_code == 409
        stale = dict(sample, expected_revision=1, contents=["192.0.2.11"])
        assert client.put(path + "/zone", json=stale).status_code == 409
        expected = seeded.json()
        expected["revision"] = 2
        expected["rrsets"][0]["ttl"] = winner["ttl"]
        assert client.get(path + "/zone").json() == expected
        assert observe(0) == 2
        print("Domain review preserved order and draft scope through outage and concurrent edits")
    with sessions() as db:
        events = db.scalars(select(Audit).where(Audit.tenant_id == tenant)).all()
        assert sum(e.action == "domain.order.status" for e in events) == 2
        edits = [e for e in events if e.action == "dns.draft.ttl"]
        assert len(edits) == 1 and edits[0].actor == user
        assert edits[0].details["ttl"] == winner["ttl"]
        assert sample["contents"][0] not in str(edits[0].details)
        assert claim["verification_value"] not in str([e.details for e in events])
    print("Draft TTL outage, competing edits and stale full update passed")
    print("Domains ownership, quota races and existing schema protection passed")


if __name__ == "__main__":
    run()
