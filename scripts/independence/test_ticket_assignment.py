"""Run explicitly against synthetic staff and a disposable support database."""

from concurrent.futures import ThreadPoolExecutor
from secrets import token_urlsafe
from threading import Barrier
from uuid import uuid4


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from fastapi.testclient import TestClient
    from sqlalchemy import select, text
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.orm import sessionmaker
    from ithute_shared.login import ProductLogin, initialize
    from ithute_customer_operations import create_app, storage as m
    from ithute_customer_operations.service import Customers
    from .rehearse import disposable

    tenant, other, member = uuid4(), uuid4(), uuid4()
    actors = [uuid4() for _ in range(4)]
    base = f"/api/v1/customer_operations/tenants/{tenant}"
    endpoint = base + "/ticket-assignment"

    def sign_in(login, actor):
        username = actor.hex + "@example.invalid"
        password = token_urlsafe(24)
        permissions = ["customer.read"]
        if actor in actors:
            permissions.append("platform.owner")
        login.provision(
            str(tenant), str(actor), username, permissions, password=password
        )
        return login.local(str(tenant), username, password)["token"]

    def unused(*args):
        raise AssertionError("Unexpected integration")

    def app(engine):
        initialize(engine, "customer_operations")
        login = ProductLogin("customer_operations", engine)
        service = Customers(
            sessionmaker(engine),
            unused,
            unused,
            lambda org, actor: org == tenant and actor in actors,
        )
        return create_app(verify=login, service=service), login

    def client(api, token):
        return TestClient(api, headers={"Authorization": "Bearer " + token})

    with disposable() as (fresh, pg):
        origin = fresh("desk_source")
        restored = fresh("desk_restored")
        m.initialize(origin)
        with origin.begin() as db:
            db.execute(
                m.Account.__table__.insert(),
                [{"tenant_id": x} for x in (tenant, other)],
            )
        api, login = app(origin)
        key = sign_in(login, member)
        staff = {sign_in(login, actor): actor for actor in actors}
        with client(api, key) as connection:
            created = connection.post(
                base + "/tickets",
                json=dict(
                    subject="Synthetic ticket", description="Synthetic description"
                ),
            )
            assert created.status_code == 201
            number = created.json()["ticket_number"]
            assert (
                connection.get(endpoint, params={"number": number}).status_code == 403
            )
        # Force a receipt failure after the ticket update reaches PostgreSQL.
        with origin.begin() as db:
            db.execute(text("""
                CREATE FUNCTION customer_operations.reject_claim() RETURNS trigger
                LANGUAGE plpgsql AS $fixture$
                BEGIN
                  RAISE EXCEPTION 'fixture receipt rejected' USING ERRCODE = '23514';
                END; $fixture$
            """))
            db.execute(text("""
                CREATE CONSTRAINT TRIGGER reject_claim
                AFTER INSERT ON customer_operations.audit
                DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
                WHEN (NEW.action = 'support.ticket.claim')
                EXECUTE FUNCTION customer_operations.reject_claim()
            """))
        with client(api, next(iter(staff))) as connection:
            preview = connection.get(endpoint, params={"number": number})
            assert preview.status_code == 200
            try:
                connection.post(endpoint, json=preview.json())
            except IntegrityError as exc:
                assert "fixture receipt rejected" in str(exc.orig)
            else:
                raise AssertionError("Expected a deferred receipt failure")
        with origin.begin() as db:
            assert (
                db.execute(select(m.SupportTicket.assigned_to_user_id)).scalar_one()
                is None
            )
            assert not db.scalar(
                select(m.AuditLog.id).where(m.AuditLog.action == "support.ticket.claim")
            )
            db.execute(text("DROP TRIGGER reject_claim ON customer_operations.audit"))
            db.execute(text("DROP FUNCTION customer_operations.reject_claim()"))
        gate = Barrier(len(staff), timeout=15)

        def attempt(token):
            with client(api, token) as connection:
                response = connection.get(endpoint, params={"number": number})
                assert response.status_code == 200
                review = response.json()
                assert review["staff_id"] == str(staff[token])
                gate.wait()
                result = connection.post(endpoint, json=review)
                return result.status_code, token, review, result.json()

        with ThreadPoolExecutor(len(staff)) as pool:
            outcomes = list(pool.map(attempt, staff))
        assert sorted(row[0] for row in outcomes) == [200, 409, 409, 409]
        ((_, winner, payload, receipt),) = [row for row in outcomes if row[0] == 200]
        assert receipt["assigned"] is True and receipt["staff_id"] == str(staff[winner])
        pg(
            "pg_dump",
            "--schema=customer_operations",
            "-Fc",
            "-f",
            "desk.dump",
            "desk_source",
        )
        pg("pg_restore", "-e", "-1", "-d", "desk_restored", "desk.dump")
        recovered, new_login = app(restored)
        with client(recovered, winner) as connection:
            assert connection.post(endpoint, json=payload).status_code == 401
        replacement = sign_in(new_login, staff[winner])
        for engine, application, provider, token in (
            (origin, api, login, winner),
            (restored, recovered, new_login, replacement),
        ):
            with client(application, token) as connection:
                assert connection.post(endpoint, json=payload).status_code == 409
                assert (
                    connection.post(
                        endpoint.replace(str(tenant), str(other)), json=payload
                    ).status_code
                    == 403
                )
                provider.logout(token)
                assert connection.post(endpoint, json=payload).status_code == 401
            with engine.connect() as db:
                (actor,) = db.scalars(select(m.SupportTicket.assigned_to_user_id))
                assert actor == staff[winner]
                event = db.execute(
                    select(m.AuditLog.__table__).where(
                        m.AuditLog.action == "support.ticket.claim"
                    )
                ).one()
                assert event.actor_user_id == actor and event.tenant_id == tenant
                assert (
                    str(event.id) == receipt["audit_id"]
                    and event.resource_id == payload["ticket_id"]
                )
                assert (
                    db.scalar(
                        text("SELECT count(*) FROM customer_operations.notifications")
                    )
                    == 1
                )
            engine.dispose()
    print(
        "One claim, three conflicts, one audit and no extra notification after restore"
    )


if __name__ == "__main__":
    run()
