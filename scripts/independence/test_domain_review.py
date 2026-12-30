"""Authenticated order review against synthetic history and its isolated restore."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe
from time import perf_counter, time
from uuid import uuid4


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker
    from ithute_domains import create_app, storage
    from ithute_domains.service import Domains
    from ithute_shared.login import ProductLogin, initialize
    from ithute_shared.licensing import ProductLicenses, Subscription
    from .measure import summarize
    from .rehearse import disposable, elapsed, snapshot

    tenant, other, subject = uuid4(), uuid4(), uuid4()
    root = "/api/v1/domains"
    path = f"{root}/tenants/{tenant}/order-review"
    name = "review.invalid"
    query = {"name": name}
    start = datetime(2024, 1, 1, tzinfo=timezone.utc)

    def unused(*_):
        raise AssertionError("Unexpected external lookup")

    def connect(engine, login, active=True):
        service = Domains(sessionmaker(engine), unused, unused, "mail.invalid")
        app = create_app(service=service, verify=login)
        ProductLicenses(
            "domains", {"solo": {"domains": ["history"]}},
            [Subscription(str(tenant), "solo", "active" if active else "canceled",
                          0, int(time()) + 900)],
            required={"dns.read": "history"},
        ).install(app)
        return TestClient(app, follow_redirects=False)

    with disposable() as (fresh, pg):
        source, restored, auth = (fresh("review_" + key) for key in ("source", "restore", "auth"))
        try:
            storage.initialize(source)
            initialize(auth, "domains")
            login = ProductLogin("domains", auth)
            password = token_urlsafe(24)
            login.provision(str(tenant), str(subject), "operator", ["dns.read"], password=password)
            # Exact name and tenant both matter. Foreign rows are deliberately newer.
            rows = [
                dict(
                    id=uuid4(), tenant_id=tenant if n < 768 else other,
                    domain_name="unrelated.invalid" if 512 <= n < 768 else name,
                    operation="register", years=1, provider="manual",
                    provider_order_id=None, status="failed" if n % 2 else "canceled",
                    response_json='{"fixture":"private"}', created_by_user_id=uuid4(),
                    created_at=start + timedelta(days=n),
                )
                for n in range(1024)
            ]
            with source.begin() as db:
                db.execute(storage.Account.__table__.insert(), [{"tenant_id": t} for t in (tenant, other)])
                db.execute(storage.DomainOrder.__table__.insert(), rows)
            expected = dict(
                tenant_id=str(tenant), name=name, total=512, claim=None, draft=None,
                items=[
                    dict(id=str(row["id"]), operation="register", status=row["status"],
                         years=1, created=row["created_at"].date().isoformat())
                    for row in reversed(rows[504:512])
                ],
            )
            before = snapshot(source)
            assert before and all(schema == "domains" for schema, _ in before)
            with connect(source, login) as client:
                result = client.post(
                    root + "/auth/login",
                    json=dict(tenant=str(tenant), username="operator", password=password),
                )
                assert result.status_code == 200
                headers = {"Authorization": "Bearer " + result.json()["token"]}
                client.headers.update(headers)
                assert client.get(path, params=query).json() == expected
                assert client.get(path.replace(str(tenant), str(other)), params=query).status_code == 403
            pg("pg_dump", "-Fc", "--schema=domains", "-f", "domains.dump", "review_source")
            pg("pg_restore", "-e", "-1", "-d", "review_restore", "domains.dump")
            assert before == snapshot(restored)
            with connect(restored, login, active=False) as denied:
                assert denied.get(path, headers=headers, params=query).status_code == 403
            with connect(restored, login) as client:
                client.headers.update(headers)

                def read(_):
                    mark = perf_counter()
                    reply = client.get(path, params=query)
                    duration = elapsed(mark)
                    assert reply.status_code == 200 and reply.json() == expected
                    assert "no-store" in reply.headers["Cache-Control"]
                    return duration

                with ThreadPoolExecutor(max_workers=4) as pool:
                    measurements = list(pool.map(read, range(40)))
                assert client.post(root + "/auth/logout").status_code == 200
                assert client.get(path, params=query).status_code == 401
            assert before == snapshot(source) == snapshot(restored)
        finally:
            source.dispose()
            restored.dispose()
            auth.dispose()
    print("Domains 1024 orders, restored read isolation, licence denial and logout passed")
    print("Restored order lookups with four readers", summarize(measurements))


if __name__ == "__main__":
    run()
