"""Bounded, synthetic mixed operator workloads with reconciled final state.

Only newly created local databases and ephemeral loopback HTTP are used. This
measures actual reviewed writes, not only small read-only screens. The SQLite
fixture mode checks the business contract, not concurrent performance or auth.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import json
from secrets import token_urlsafe
from threading import Barrier
from time import perf_counter, time
from uuid import UUID, uuid4

from httpx import Client
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient
from ithute_shared import ProductSession
from ithute_shared.login import ProductLogin, initialize
from ithute_shared.licensing import ProductLicenses, Subscription

from .measure import summarize
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, elapsed
from .reviewed_workload import PROCESS_RSS_LIMIT_MIB, process_peak_rss_mib

PRODUCTS = ("domains", "hardware", "hosting", "mail_operations")
ROWS = 512
ROUNDS = 24
READS = 8


def unused(*args, **kwargs):
    raise AssertionError("An external provider must never be called")


def prepare(product, engine, tenants, actors, readers, *, sqlite=False):
    if product == "domains":
        from ithute_domains import create_app, storage as m
        from ithute_domains.service import Domains, Package

        feature, read, manage = "dns", "dns.read", "dns.manage"
        service = Domains(
            sessionmaker(engine),
            lambda t: Package(t, True, 1, 2),
            unused,
            "mail.example.invalid",
            certificate=unused,
        )
    elif product == "hardware":
        from ithute_hardware import create_app, storage as m
        from ithute_hardware.service import Hardware, Binding

        feature, read, manage = "hardware", "hardware.read", "hardware.manage"
        bindings = {}
        service = Hardware(
            sessionmaker(engine), lambda t, s: bindings.get((t, s)), unused
        )
    elif product == "hosting":
        from ithute_hosting import create_app, storage as m
        from ithute_hosting.service import Hosting, Package

        feature, read, manage = "reserve", "hosting.read", "hosting.manage"
        plans = {
            t: Package(
                t,
                uuid4(),
                "local",
                "Local",
                True,
                1024,
                1000,
                512,
                1,
                1024,
                ROWS,
                ROWS * 256,
                1024,
            )
            for t in tenants
        }
        service = Hosting(sessionmaker(engine), plans.get, unused, unused, unused)
    else:
        from ithute_mail_operations import create_app, storage as m
        from ithute_mail_operations.service import Operations, QueueSnapshot

        feature, read, manage = "queue", "mail.queue.read", "mail.queue.review"
        snapshots = {
            t: QueueSnapshot(t, uuid4(), tuple(f"{n:05X}" for n in range(ROWS)))
            for t in tenants
        }
        service = Operations(
            sessionmaker(engine),
            unused,
            unused,
            unused,
            "gateway.invalid",
            "mail.example.invalid",
            queue=snapshots.get,
        )
    if sqlite:
        m.Base.metadata.create_all(engine)
    else:
        m.initialize(engine)
    sessions = sessionmaker(engine)
    expected = {}
    with sessions.begin() as db:
        db.add_all(m.Account(tenant_id=t) for t in tenants)
        db.flush()
        for tenant, actor in zip(tenants, actors, strict=True):
            if product == "domains":
                key = uuid4()
                name = f"{tenant}.invalid"
                db.add(
                    m.Domain(
                        id=key,
                        tenant_id=tenant,
                        ascii_name=name,
                        unicode_name=name,
                        status=m.DomainStatus.verified,
                        ownership_verified_at=datetime.now(timezone.utc),
                        dns_mode=m.DomainDnsMode.platform,
                        verification_token_hash="synthetic-no-token",
                        verification_token_hint="fixture",
                        verification_record_name="_test." + name,
                        created_by_user_id=actor,
                        zone_revision=ROWS,
                    )
                )
                db.flush()
                for n in range(ROWS):
                    fqdn = f"www{n:03d}.{name}"
                    db.add(
                        m.Record(
                            domain_id=key,
                            name=fqdn,
                            rtype="A",
                            ttl=300,
                            contents=["192.0.2.1"],
                        )
                    )
                    expected[tenant, n] = dict(
                        domain_id=str(key), domain=name, name=fqdn, type="A"
                    )
            elif product == "hardware":
                for n in range(ROWS):
                    key, server = uuid4(), uuid4()
                    tag, name = f"TEST-{n:03d}", f"Fixture {tenant} {n}"
                    db.add(
                        m.Equipment(
                            id=key,
                            tenant_id=tenant,
                            tag=tag,
                            name=name,
                            server_id=server,
                        )
                    )
                    bindings[tenant, server] = Binding(tenant, server, name)
                    expected[tenant, n] = dict(
                        tenant_id=str(tenant),
                        equipment_id=str(key),
                        server_id=str(server),
                        tag=tag,
                        name=name,
                    )
                db.flush()
                db.add_all(
                    m.Audit(
                        equipment_id=UUID(row["equipment_id"]),
                        actor=actor,
                        action="register",
                        reference=UUID(row["equipment_id"]),
                    )
                    for (org, _), row in expected.items()
                    if org == tenant
                )

            elif product == "hosting":
                # Representative previously queued, unclaimed local reservations,
                # with the exact original creation evidence. Never allocate a database.
                for n in range(ROWS):
                    key, node = uuid4(), uuid4()
                    name = f"fixture{n:03d}"
                    row = dict(
                        id=str(key),
                        node_id=str(node),
                        project_id=None,
                        engine="postgresql",
                        database_name=name,
                        storage_mb=256,
                    )
                    db.add(
                        m.HostingDatabase(
                            id=key,
                            tenant_id=tenant,
                            node_id=node,
                            database_name=name,
                            engine="postgresql",
                            username=uuid4().hex,
                            encrypted_password="synthetic-no-credential",
                            internal_port=5432,
                            storage_mb=256,
                            status="queued",
                            operation="provision",
                            created_by_user_id=actor,
                        )
                    )
                    db.add(
                        m.Audit(
                            tenant_id=tenant,
                            actor=actor,
                            action="hosting.database.create",
                            resource="hosting_database",
                            resource_id=key,
                            details=json.dumps(
                                {k: v for k, v in row.items() if k != "id"},
                                sort_keys=True,
                            ),
                        )
                    )
                    expected[tenant, n] = row
            else:
                # A realistic local audit history: every other deferred item
                # already has a completed review, but no mail was dispatched.
                reviewer = readers[tenants.index(tenant)]
                requested_at = datetime.now(timezone.utc) - timedelta(minutes=10)
                decided_at = requested_at + timedelta(seconds=10)
                for n in range(ROWS):
                    snapshot_id, queue_id = snapshots[tenant].id, f"{n:05X}"
                    expected[tenant, n] = dict(
                        snapshot_id=str(snapshot_id), queue_id=queue_id, action="retry"
                    )
                    if n >= ROUNDS:
                        db.add(
                            m.QueueReview(
                                tenant_id=tenant,
                                snapshot_id=snapshot_id,
                                queue_id=queue_id,
                                action="retry",
                                actor=actor,
                                created_at=requested_at,
                            )
                        )
                        db.add_all(
                            [
                                m.Audit(
                                    tenant_id=tenant,
                                    actor=actor,
                                    resource=queue_id,
                                    action="queue.review.retry",
                                    created_at=requested_at,
                                ),
                                m.Audit(
                                    tenant_id=tenant,
                                    actor=reviewer,
                                    resource=f"{snapshot_id}/{queue_id}/retry",
                                    action="queue.approved",
                                    created_at=decided_at,
                                ),
                            ]
                        )

    def app(verify):
        instance = create_app(verify=verify, service=service)
        ProductLicenses(
            product,
            {"local": {product: [feature]}},
            [
                Subscription(str(t), "local", "active", 0, int(time()) + 3600)
                for t in tenants
            ],
            required={
                read: feature,
                manage: feature,
                **(
                    {"mail.queue.approve": feature}
                    if product == "mail_operations"
                    else {}
                ),
            },
        ).install(instance)
        return instance

    return app, expected, sessions, m, [read], [read, manage]


def exercise(product, engine, auth=None, *, secured=False):
    tenants = (uuid4(), uuid4())
    actors, readers = (uuid4(), uuid4()), (uuid4(), uuid4())
    local = auth is None
    app, expected, sessions, m, read, manage = prepare(
        product, engine, tenants, actors, readers, sqlite=local
    )
    if product == "hardware":
        read = [*read, "platform.owner"]
        manage = [*manage, "platform.owner"]
    if product == "mail_operations":
        read = [*read, "mail.queue.approve"]
    root = "/api/v1/" + product
    resource = {
        "domains": "draft-ttl",
        "hardware": "maintenance-review",
        "hosting": "databases/cancel",
        "mail_operations": "queue/reviews",
    }[product]
    deadline = int(time()) + 1800
    grants, logins = {}, {}
    if local:

        async def verify(token):
            return grants.get(token)

        login = None
    else:
        initialize(auth, product)
        policy = None
        if secured:
            from ithute_shared.security import ProductSecurity, initialize as controls

            controls(auth, product)
            policy = ProductSecurity(product, auth)
        login = ProductLogin(product, auth, security=policy)
        verify = login

    def path(tenant):
        return f"{root}/tenants/{tenant}/{resource}"

    def query(tenant, n):
        row = expected[tenant, n]
        if product == "domains":
            return {k: row[k] for k in ("domain_id", "name", "type")}
        if product == "hardware":
            return {"tag": row["tag"]}
        if product == "hosting":
            return {"id": row["id"]}
        return {}

    def read_url(tenant, n=0):
        if product == "mail_operations":
            row = expected[tenant, n]
            return (
                path(tenant) + f"/{row['snapshot_id']}/{row['queue_id']}/retry/receipt"
            )
        return path(tenant) + ("/status" if product in ("domains", "hosting") else "")

    def business_url(tenant):
        if product in ("hosting", "mail_operations"):
            return f"{root}/tenants/{tenant}/" + (
                "usage" if product == "hosting" else "queue"
            )
        return read_url(tenant)

    def state(tenant, n, changed=False, revision=0):
        row = expected[tenant, n]
        if product == "domains":
            return dict(
                row,
                ttl=600 if changed else 300,
                revision=ROWS + revision,
                published=False,
            )
        if product == "hardware":
            return dict(
                row,
                previous=deadline if changed else None,
                revision=2 if changed else 1,
            )
        if product == "hosting":
            return dict(
                row, tenant_id=str(tenant), status="cancelled" if changed else "queued"
            )
        return dict(
            row,
            tenant_id=str(tenant),
            status="approved" if changed else "pending",
            dispatched=False,
        )

    with ExitStack() as stack:
        if local:
            instance = app(verify)

            def client():
                return stack.enter_context(TestClient(instance))

        else:
            origin = stack.enter_context(_loopback(app(verify)))

            def client():
                return stack.enter_context(
                    Client(
                        base_url=origin,
                        timeout=20,
                        trust_env=False,
                        follow_redirects=False,
                    )
                )

        def account(lane, role):
            tenant = tenants[lane]
            subject = (actors if role == "writer" else readers)[lane]
            rights = manage if role == "writer" else read
            name, password = role, token_urlsafe(24)
            if local:
                token = token_urlsafe(24)
                grants[token] = ProductSession(
                    product,
                    str(subject),
                    str(tenant),
                    frozenset(rights),
                    int(time()) + 3600,
                )
                logins[lane, role] = token
            else:
                login.provision(
                    str(tenant), str(subject), name, rights, password=password
                )
                logins[lane, role] = dict(
                    tenant=str(tenant), username=name, password=password
                )

        for i in range(2):
            account(i, "writer")
            account(i, "reader")

        def sign_in(c, i, role):
            auth_data = logins[i, role]
            if local:
                token, duration = auth_data, None
            else:
                start = perf_counter()
                reply = c.post(root + "/auth/login", json=auth_data)
                duration = elapsed(start)
                assert (
                    reply.status_code == 200
                    and "no-store" in reply.headers["cache-control"]
                )
                token = reply.json()["token"]
            c.headers["Authorization"] = "Bearer " + token
            return token, duration

        writers, viewers, ephemeral = ([client() for _ in tenants] for _ in range(3))
        tokens = [
            (sign_in(writers[i], i, "writer")[0], sign_in(viewers[i], i, "reader")[0])
            for i in range(2)
        ]
        approvers, reviewer_tokens = [], []
        if product == "mail_operations":
            approvers = [client() for _ in tenants]
            reviewer_tokens = [
                sign_in(c, i, "reader")[0] for i, c in enumerate(approvers)
            ]

        def read_at(c, tenant, n):
            start = perf_counter()
            result = c.get(read_url(tenant, n), params=query(tenant, n))
            duration = elapsed(start)
            assert result.status_code == 200, result.status_code
            assert "no-store" in result.headers["cache-control"]
            return result.json(), duration

        def payload(before):
            if product == "domains":
                return {k: v for k, v in before.items() if k != "published"} | {
                    "previous": 300,
                    "ttl": 600,
                }
            if product == "hardware":
                return dict(before, until=deadline)
            return {
                k: v
                for k, v in before.items()
                if k not in ("tenant_id", "status", "dispatched")
            }

        def write(i, n):
            c, tenant = writers[i], tenants[i]
            if product == "mail_operations":
                return queue_write(i, n)
            start = perf_counter()
            before, _ = read_at(c, tenant, n)
            assert before == state(tenant, n, revision=n)
            change = payload(before)
            assert viewers[i].post(path(tenant), json=change).status_code == 403
            reply = c.post(path(tenant), json=change)
            assert reply.status_code == 200, reply.status_code
            if product == "domains":
                assert reply.json() == dict(
                    change, revision=ROWS + n + 1, published=False
                )
                audit_id = None
            elif product == "hosting":
                assert reply.json() == {
                    k: v
                    for k, v in state(tenant, n, True).items()
                    if k in ("id", "tenant_id", "status", "database_name", "storage_mb")
                }
                audit_id = None
            else:
                audit_id = reply.json()["audit_id"]
                assert reply.json() == dict(change, audit_id=audit_id)
            after, _ = read_at(c, tenant, n)
            assert after == state(tenant, n, True, n + 1)
            assert c.post(path(tenant), json=change).status_code == 409
            return elapsed(start), audit_id

        def queue_write(i, n):
            c, reviewer, tenant = writers[i], approvers[i], tenants[i]
            start = perf_counter()
            change = expected[tenant, n]
            receipt = read_url(tenant, n)
            assert c.get(receipt).status_code == 404
            assert (
                reviewer.post(path(tenant) + "/request", json=change).status_code == 403
            )
            result = c.post(path(tenant) + "/request", json=change)
            assert result.status_code == 200 and result.json() == state(tenant, n)
            pending, _ = read_at(c, tenant, n)
            assert pending == state(tenant, n)
            assert (
                c.post(
                    path(tenant) + "/decision", json=dict(change, decision="approved")
                ).status_code
                == 403
            )
            approval = reviewer.post(
                path(tenant) + "/decision", json=dict(change, decision="approved")
            )
            assert approval.status_code == 200 and approval.json() == {
                "status": "approved",
                "dispatched": False,
            }
            assert c.get(receipt).json() == state(tenant, n, True)
            assert c.post(path(tenant) + "/request", json=change).json() == state(
                tenant, n, True
            )
            assert (
                c.post(
                    path(tenant) + "/request", json=dict(change, action="delete")
                ).status_code
                == 409
            )
            assert (
                reviewer.post(
                    path(tenant) + "/decision", json=dict(change, decision="rejected")
                ).status_code
                == 409
            )
            return elapsed(start), None

        def read_batch(i, n):
            spans = []
            for k in range(READS):
                if product in ("hosting", "mail_operations"):
                    start = perf_counter()
                    reply = viewers[i].get(business_url(tenants[i]))
                    assert (
                        reply.status_code == 200
                        and "no-store" in reply.headers["cache-control"]
                    )
                    if product == "hosting":
                        count = reply.json()["hosting_database_count"]
                        assert count in (ROWS - n, ROWS - n - 1)
                        assert (
                            reply.json()["hosting_database_storage_bytes"]
                            == count * 256 * 1024**2
                        )
                        if k % 4 == 0:
                            listing = viewers[i].get(
                                f"{root}/tenants/{tenants[i]}/databases"
                            )
                            assert (
                                listing.status_code == 200
                                and "no-store" in listing.headers["cache-control"]
                            )
                            items = listing.json()["items"]
                            ids = {row["id"]: row for row in items}
                            assert len(items) == len(ids) == ROWS
                            for index in range(ROWS):
                                row = expected[tenants[i], index]
                                item = ids[row["id"]]
                                assert all(
                                    item[key] == value for key, value in row.items()
                                )
                                permitted = (
                                    {"cancelled"}
                                    if index < n
                                    else (
                                        {"queued", "cancelled"}
                                        if index == n
                                        else {"queued"}
                                    )
                                )
                                assert item["status"] in permitted
                                assert (
                                    "encrypted_password" not in item
                                    and item["host"] is None
                                )
                    else:
                        assert reply.json() == {
                            "snapshot_id": expected[tenants[i], 0]["snapshot_id"],
                            "deferred": [f"{index:05X}" for index in range(ROWS)],
                        }
                        pending = viewers[i].get(path(tenants[i]))
                        assert (
                            pending.status_code == 200
                            and "no-store" in pending.headers["cache-control"]
                        )
                        assert pending.json() in ([], [expected[tenants[i], n]])
                    spans.append(elapsed(start))
                    continue
                slot = ROUNDS + (n * 19 + k * 31) % (ROWS - ROUNDS)
                observed, duration = read_at(viewers[i], tenants[i], slot)
                # Concurrent readers may observe either committed zone revision,
                # but never stale/partial record values or another tenant.
                revisions = (n, n + 1) if product == "domains" else (0,)
                assert any(
                    observed == state(tenants[i], slot, revision=r) for r in revisions
                )
                spans.append(duration)
            return spans

        def transient(i):
            c = ephemeral[i]
            token, duration = sign_in(c, i, "reader")
            assert token not in tokens[i]
            assert (
                c.get(
                    business_url(tenants[1 - i]), params=query(tenants[1 - i], 0)
                ).status_code
                == 403
            )
            assert c.post(root + "/auth/logout").status_code == 200
            assert login.resolve(token) is None
            return duration

        for i in range(2):
            assert (
                viewers[i]
                .get(business_url(tenants[1 - i]), params=query(tenants[1 - i], 0))
                .status_code
                == 403
            )
            if product == "mail_operations":
                status = (
                    writers[i]
                    .post(
                        path(tenants[i]) + "/request", json=expected[tenants[1 - i], 0]
                    )
                    .status_code
                )
                assert status == 409
            else:
                foreign, _ = read_at(writers[1 - i], tenants[1 - i], 0)
                status = (
                    writers[i].post(path(tenants[i]), json=payload(foreign)).status_code
                )
                assert status == (403 if product == "hardware" else 404)

        reads, writes, audits, signed = [], [], [], []
        if local:
            for n in range(ROUNDS):
                for i in range(2):
                    duration, audit = write(i, n)
                    writes.append(duration)
                    audits.append(audit)
                    reads.extend(read_batch(i, n))
        else:
            gate = Barrier(6, timeout=20)
            with ThreadPoolExecutor(max_workers=6) as pool:
                for n in range(ROUNDS):

                    def lane(index):
                        gate.wait()
                        if index < 2:
                            return write(index, n)
                        if index < 4:
                            return read_batch(index - 2, n)
                        return transient(index - 4)

                    left, right, a, b, x, y = pool.map(lane, range(6))
                    for duration, audit in (left, right):
                        writes.append(duration)
                        audits.append(audit)
                    reads.extend(a + b)
                    signed.extend([x, y])
            for i in range(2):
                pairs = list(zip((writers[i], viewers[i]), tokens[i], strict=True))
                if reviewer_tokens:
                    pairs.append((approvers[i], reviewer_tokens[i]))
                for c, token in pairs:
                    assert c.post(root + "/auth/logout").status_code == 200
                    assert login.resolve(token) is None
                    assert (
                        c.get(
                            business_url(tenants[i]), params=query(tenants[i], 0)
                        ).status_code
                        == 401
                    )

    # Reconcile every stored identity, value and review audit, not only sampled reads.
    with sessions() as db:
        events = db.scalars(select(m.Audit)).all()
        if product == "domains":
            records = db.scalars(select(m.Record)).all()
            indexed = {(str(r.domain_id), r.name): r for r in records}
            assert len(records) == len(indexed) == len(expected)
            zones = {z.tenant_id: z for z in db.scalars(select(m.Domain))}
            assert set(zones) == set(tenants)
            assert len(events) == ROUNDS * 2
            for (tenant, n), row in expected.items():
                record = indexed[row["domain_id"], row["name"]]
                assert record.ttl == (600 if n < ROUNDS else 300)
                assert record.rtype == "A" and record.contents == ["192.0.2.1"]
                assert str(zones[tenant].id) == row["domain_id"]
                assert zones[tenant].zone_revision == ROWS + ROUNDS
            actual = {
                (
                    e.tenant_id,
                    e.actor,
                    str(e.resource),
                    e.action,
                    e.details["name"],
                    e.details["type"],
                    e.details["previous"],
                    e.details["ttl"],
                    e.details["revision"],
                )
                for e in events
            }
            assert actual == {
                (
                    t,
                    actor,
                    expected[t, n]["domain_id"],
                    "dns.draft.ttl",
                    expected[t, n]["name"],
                    "A",
                    300,
                    600,
                    ROWS + n + 1,
                )
                for t, actor in zip(tenants, actors, strict=True)
                for n in range(ROUNDS)
            }
        elif product == "hardware":
            records = db.scalars(select(m.Equipment)).all()
            indexed = {str(r.id): r for r in records}
            assert len(records) == len(indexed) == len(expected)
            actor_by_tenant = dict(zip(tenants, actors, strict=True))
            for (tenant, n), row in expected.items():
                asset = indexed[row["equipment_id"]]
                assert (
                    asset.tenant_id,
                    str(asset.server_id),
                    asset.tag,
                    asset.name,
                ) == (tenant, row["server_id"], row["tag"], row["name"])
                assert not asset.retired and asset.last_seen is None
                assert asset.maintenance_until == (deadline if n < ROUNDS else None)
            assert len(events) == len(expected) + 2 * ROUNDS
            registers = {str(e.equipment_id) for e in events if e.action == "register"}
            assert registers == set(indexed)
            changes = [e for e in events if e.action == "maintenance"]
            assert len(changes) == 2 * ROUNDS
            assert {str(e.id) for e in changes} == set(audits)
            assert {str(e.equipment_id) for e in changes} == {
                row["equipment_id"] for (_, n), row in expected.items() if n < ROUNDS
            }
            assert all(
                e.reference == e.equipment_id
                and e.actor == actor_by_tenant[indexed[str(e.equipment_id)].tenant_id]
                for e in events
            )
        elif product == "hosting":
            records = db.scalars(select(m.HostingDatabase)).all()
            indexed = {str(r.id): r for r in records}
            assert len(records) == len(indexed) == len(expected)
            assert len(events) == len(expected) + 2 * ROUNDS
            for (tenant, n), row in expected.items():
                record = indexed[row["id"]]
                actor = actors[tenants.index(tenant)]
                assert (
                    record.tenant_id,
                    record.created_by_user_id,
                    str(record.node_id),
                    record.database_name,
                    record.engine,
                    record.storage_mb,
                    record.project_id,
                ) == (
                    tenant,
                    actor,
                    row["node_id"],
                    row["database_name"],
                    row["engine"],
                    row["storage_mb"],
                    None,
                )
                assert record.status == ("cancelled" if n < ROUNDS else "queued")
                assert (record.completed_at is not None) == (n < ROUNDS)
                assert record.internal_host is None and record.claimed_at is None
                assert record.encrypted_password == "synthetic-no-credential"
            event_keys = {
                (e.tenant_id, e.actor, str(e.resource_id), e.resource, e.action)
                for e in events
            }
            assert event_keys == {
                (t, actors[tenants.index(t)], row["id"], "hosting_database", action)
                for (t, n), row in expected.items()
                for action in (
                    ("hosting.database.create", "hosting.database.cancelled")
                    if n < ROUNDS
                    else ("hosting.database.create",)
                )
            }
        else:
            records = db.scalars(select(m.QueueReview)).all()
            assert len(records) == 2 * ROWS and len(events) == 4 * ROWS
            assert {
                (r.tenant_id, r.actor, str(r.snapshot_id), r.queue_id, r.action)
                for r in records
            } == {
                (
                    t,
                    actors[tenants.index(t)],
                    row["snapshot_id"],
                    row["queue_id"],
                    "retry",
                )
                for (t, n), row in expected.items()
            }
            requested = {
                (r.tenant_id, r.actor, r.queue_id, r.created_at) for r in records
            }
            assert {
                (e.tenant_id, e.actor, e.resource, e.created_at)
                for e in events
                if e.action == "queue.review.retry"
            } == requested
            assert {
                (e.tenant_id, e.actor, e.resource)
                for e in events
                if e.action == "queue.approved"
            } == {
                (
                    t,
                    readers[tenants.index(t)],
                    f"{row['snapshot_id']}/{row['queue_id']}/retry",
                )
                for (t, n), row in expected.items()
            }
    assert len(writes) == 2 * ROUNDS and len(reads) == 2 * ROUNDS * READS
    result = dict(
        product=product,
        records=len(expected),
        tenants=2,
        writes=len(writes),
        reads_checked=len(reads),
        concurrent_reads=len(reads) if not local else 0,
        audits_checked=len(events),
        audit_verified=True,
        mode="sqlite-sequential-fixture" if local else "postgresql-loopback",
        security=secured,
    )
    if not local:
        assert len(signed) == 2 * ROUNDS
        for name, values in (
            ("reviewed_workflow", writes),
            ("read", reads),
            ("login", signed),
        ):
            result[name] = summarize(values)
            result[name + "_over_two_seconds"] = sum(v > 2000 for v in values)
    return result


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture-only", action="store_true")
    parser.add_argument("--security", action="store_true")
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    products = tuple(reversed(PRODUCTS)) if args.reverse else PRODUCTS
    if args.fixture_only:
        if args.security:
            parser.error("Fixture-only mode cannot verify authentication security")
        for product in products:
            engine = create_engine(
                "sqlite://",
                poolclass=StaticPool,
                connect_args={"check_same_thread": False},
                execution_options={"schema_translate_map": {product: None}},
            )
            try:
                print(json.dumps(exercise(product, engine)), flush=True)
            finally:
                engine.dispose()
    else:
        with disposable() as (fresh, _):
            for product in products:
                engine, auth = fresh(product + "_review_data"), fresh(
                    product + "_review_auth"
                )
                try:
                    report = exercise(product, engine, auth, secured=args.security)
                    peak = process_peak_rss_mib()
                    report.update(
                        product_order="reverse" if args.reverse else "forward",
                        python_process_peak_rss_mib=round(peak, 2),
                        python_process_rss_limit_mib=PROCESS_RSS_LIMIT_MIB,
                        python_process_rss_within_bound=peak <= PROCESS_RSS_LIMIT_MIB,
                        within_declared_bounds=(
                            peak <= PROCESS_RSS_LIMIT_MIB
                            and all(report[name + "_over_two_seconds"] == 0
                                    for name in ("reviewed_workflow", "read", "login"))
                        ),
                    )
                    # This process runs products in the documented order.
                    # Peak RSS is a cumulative upper bound, not an attributed
                    # per-product memory sample or total deployment capacity.
                    print(json.dumps(report), flush=True)
                finally:
                    engine.dispose()
                    auth.dispose()


if __name__ == "__main__":
    run()
