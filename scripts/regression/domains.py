"""Exercise ownership uniqueness and tenant locks on a disposable loopback database."""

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
from ithute_domains import create_app
from ithute_domains.service import Domains, Package
from ithute_domains.storage import initialize, Account, Domain, Audit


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
            frozenset({"dns.manage"}),
            int(time.time()) + 120,
        )

    service = Domains(
        sessions, lambda t: Package(t, True, 1, 1), lambda n: [], "mail.example.invalid"
    )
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
    print("Domains ownership, quota races and existing schema protection passed")


if __name__ == "__main__":
    run()
