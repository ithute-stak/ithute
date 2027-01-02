"""Exercise one unpublished address insert under contention and after restore."""

from concurrent.futures import ThreadPoolExecutor
from secrets import token_urlsafe
from threading import Barrier
from time import time
from uuid import uuid4


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from fastapi.testclient import TestClient
    from fastapi.responses import JSONResponse
    from sqlalchemy import select
    from sqlalchemy.orm import sessionmaker
    from ithute_domains import create_app, storage
    from ithute_domains.service import Domains, Package
    from ithute_shared.login import ProductLogin, initialize
    from ithute_shared.licensing import ProductLicenses, Subscription
    from .rehearse import disposable, snapshot

    tenant, operator = uuid4(), uuid4()
    root = "/api/v1/domains"
    prefix = f"{root}/tenants/{tenant}"
    path = prefix + "/draft-address"
    zone = "review.invalid"
    query = dict(domain=zone, name="www." + zone)
    challenge = {}
    unavailable = False

    def plan(scope):
        assert scope == tenant
        if unavailable:
            raise OSError("synthetic outage")
        return Package(tenant, True, 1, 0)

    def connect(engine, active=True, *, drop_ttl=False):
        service = Domains(
            sessionmaker(engine), plan, challenge.__getitem__, "mail.invalid"
        )
        app = create_app(service=service, verify=login)
        ProductLicenses(
            "domains",
            {"solo": {"domains": ["edit"]}},
            [
                Subscription(
                    str(tenant),
                    "solo",
                    "active" if active else "canceled",
                    0,
                    int(time()) + 900,
                )
            ],
            required={"dns.read": "edit", "dns.manage": "edit"},
        ).install(app)
        if drop_ttl:
            @app.middleware("http")
            async def unavailable_ttl_reply(request, call_next):
                response = await call_next(request)
                if request.method == "POST" and request.url.path == prefix + "/draft-ttl":
                    assert response.status_code == 200
                    return JSONResponse({"detail": "Synthetic reply unavailable"}, 503)
                return response
        return TestClient(app, follow_redirects=False)

    with disposable() as (fresh, pg):
        source, restored, auth = (
            fresh("address_" + key) for key in ("source", "restore", "auth")
        )
        try:
            storage.initialize(source)
            initialize(auth, "domains")
            login = ProductLogin("domains", auth)
            password = token_urlsafe(24)
            login.provision(
                str(tenant),
                str(operator),
                "editor",
                ["dns.read", "dns.manage"],
                password=password,
            )
            with source.begin() as db:
                db.execute(storage.Account.__table__.insert(), {"tenant_id": tenant})
            with connect(source) as client:
                reply = client.post(
                    root + "/auth/login",
                    json=dict(tenant=str(tenant), username="editor", password=password),
                )
                assert reply.status_code == 200
                headers = {"Authorization": "Bearer " + reply.json()["token"]}
                client.headers.update(headers)
                claim = client.post(prefix + "/claims", json={"name": zone})
                assert claim.status_code == 201
                data = claim.json()
                challenge[data["verification_record_name"]] = [
                    data["verification_value"]
                ]
                url = prefix + "/claims/" + data["id"]
                assert client.post(url + "/verify").json() == {"verified": True}
                challenge.clear()
                change = dict(
                    **query,
                    domain_id=data["id"],
                    revision=0,
                    ttl=600,
                    addresses=["192.0.2.4", "192.0.2.5"],
                )
                assert client.get(path, params=query).json() == {
                    **change,
                    "addresses": [],
                    "ttl": None,
                    "published": False,
                    "tenant_id": str(tenant),
                }
                original = snapshot(source)
                unavailable = True
                assert client.post(path, json=change).status_code == 503
                unavailable = False
                with connect(source, active=False) as denied:
                    assert (
                        denied.post(path, headers=headers, json=change).status_code
                        == 403
                    )
                assert snapshot(source) == original

                gate = Barrier(2, timeout=15)

                def insert(body):
                    gate.wait()
                    return client.post(path, json=body).status_code

                candidates = [change, {**change, "addresses": ["192.0.2.7"]}]
                with ThreadPoolExecutor(max_workers=2) as pool:
                    statuses = list(pool.map(insert, candidates))
                assert sorted(statuses) == [200, 409], statuses
                # Reconcile by reading the exact owner, without either response body.
                winner = candidates[statuses.index(200)]
                expected = {
                    **winner,
                    "tenant_id": str(tenant),
                    "published": False,
                    "revision": 1,
                }
                assert client.get(path, params=query).json() == expected
                assert client.post(path, json=winner).status_code == 409
                assert client.get(url + "/zone").json() == dict(
                    revision=1,
                    published=False,
                    rrsets=[
                        dict(
                            name=query["name"],
                            type="A",
                            ttl=600,
                            records=[
                                dict(content=v, disabled=False)
                                for v in winner["addresses"]
                            ],
                        )
                    ],
                )
            before = snapshot(source)
            pg(
                "pg_dump",
                "-Fc",
                "--schema=domains",
                "-f",
                "address.dump",
                "address_source",
            )
            pg("pg_restore", "-e", "-1", "-d", "address_restore", "address.dump")
            with connect(restored) as client:
                client.headers.update(headers)
                assert client.get(path, params=query).json() == expected
                assert (
                    client.post(path, json={**winner, "revision": 1}).status_code == 409
                )
                # Simulate incomplete claim evidence on the disposable copy only.
                # Preserve the original for readback and compare the audit trail.
                with sessionmaker(restored)() as db:
                    original_claim = db.scalars(select(storage.Domain)).one()
                    stamp = original_claim.ownership_verified_at
                    updated = original_claim.updated_at
                assert stamp is not None
                ttl = prefix + "/draft-ttl"
                assert len(client.get(ttl).json()["items"]) == 1
                ttl_record = dict(domain_id=data["id"], name=query["name"], type="A")
                assert client.get(ttl + "/status", params=ttl_record).json() == {
                    **ttl_record, "domain": zone, "ttl": 600, "revision": 1, "published": False,
                }
                for verification, revision in ((None, 1), (stamp, -1)):
                    with sessionmaker(restored).begin() as db:
                        claim = db.scalars(select(storage.Domain)).one()
                        claim.ownership_verified_at = verification
                        claim.zone_revision = revision
                    damaged = snapshot(restored)
                    assert client.get(path, params=query).status_code == 409
                    assert client.get(url + "/zone").status_code == 409
                    assert client.get(url + "/mail-preview").status_code == 409
                    assert client.get(ttl).json() == {"items": [], "more": False}
                    assert client.get(ttl + "/status", params=ttl_record).status_code == 404
                    edit = dict(
                        **query,
                        domain_id=data["id"],
                        revision=1,
                        type="A",
                        previous=600,
                        ttl=900,
                    )
                    assert client.post(ttl, json=edit).status_code == 409
                    replacement = dict(
                        name=query["name"],
                        type="A",
                        contents=["192.0.2.99"],
                        ttl=900,
                        expected_revision=1,
                    )
                    assert (
                        client.put(url + "/zone", json=replacement).status_code == 409
                    )
                    assert snapshot(restored) == damaged
                with sessionmaker(restored).begin() as db:
                    claim = db.scalars(select(storage.Domain)).one()
                    claim.ownership_verified_at = stamp
                    claim.zone_revision = 1
                    # Fixture edits also advance the ORM's update timestamp.
                    claim.updated_at = updated
                assert client.get(path, params=query).json() == expected
                assert len(client.get(ttl).json()["items"]) == 1
                assert client.post(root + "/auth/logout").status_code == 200
                assert client.get(path, params=query).status_code == 401
            with sessionmaker(restored)() as db:
                audit = storage.Audit
                entry = db.scalars(
                    select(audit).where(audit.action == "dns.draft")
                ).one()
                assert entry.actor == operator and entry.tenant_id == tenant
                assert str(entry.resource) == data["id"]
                assert entry.details == dict(
                    name=query["name"],
                    type="A",
                    revision=1,
                    operation="insert",
                    ttl=600,
                    count=len(winner["addresses"]),
                )
            assert before == snapshot(source) == snapshot(restored)
            # An actual committed TTL change survives a lost HTTP reply on the
            # restored copy. No second write is needed to read current metadata.
            with connect(restored, drop_ttl=True) as client:
                reply = client.post(
                    root + "/auth/login",
                    json=dict(tenant=str(tenant), username="editor", password=password),
                )
                assert reply.status_code == 200
                client.headers["Authorization"] = "Bearer " + reply.json()["token"]
                edit = dict(**ttl_record, domain=zone, revision=1, previous=600, ttl=900)
                assert client.post(ttl, json=edit).status_code == 503
                after = snapshot(restored)
                unavailable = True
                observed = {**ttl_record, "domain": zone, "ttl": 900, "revision": 2, "published": False}
                for _ in range(2):
                    status = client.get(ttl + "/status", params=ttl_record)
                    assert status.status_code == 200 and status.json() == observed
                    assert "no-store" in status.headers["cache-control"]
                assert client.get(url + "/zone").json()["rrsets"] == [
                    dict(name=query["name"], type="A", ttl=900,
                         records=[dict(content=v, disabled=False) for v in winner["addresses"]])
                ]
                assert after == snapshot(restored)
                with sessionmaker(restored)() as db:
                    event = db.scalars(
                        select(storage.Audit).where(storage.Audit.action == "dns.draft.ttl")
                    ).one()
                    assert event.actor == operator and event.tenant_id == tenant
                    assert event.details == dict(name=query["name"], type="A", previous=600, ttl=900, revision=2)
                assert before == snapshot(source)
                assert client.post(root + "/auth/logout").status_code == 200
                assert client.get(ttl + "/status", params=ttl_record).status_code == 401
        finally:
            for engine in (source, restored, auth):
                engine.dispose()
    print(
        "Domains draft address race, outage, licence, lost reply, audit and restore passed; restored TTL comparison after lost reply passed"
    )


if __name__ == "__main__":
    run()
