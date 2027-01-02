"""Actual restricted restored queue-decision workload, wholly synthetic.

Each of four security/order modes checks 1024 existing reviews, 48 separate
review/decision/receipt workflows and 384 concurrent historical/current reads.
No transport, external provider, actual dispatch, deletion or production data.
"""
from contextlib import ExitStack
from datetime import datetime, timezone, timedelta
import json
from secrets import token_urlsafe
from threading import Event
from time import perf_counter, time
from uuid import uuid4

from httpx import Client
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker
from ithute_mail_operations import create_app, storage as m
from ithute_mail_operations.service import Operations, QueueSnapshot
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize as initialize_login

from .mail_queue_recovery_browser import restricted_queue
from .mail_queue_workload_delta import compare
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .reviewed_workload import ROUNDS, evidence, measure_batches, reader_indices
from .workload_fixture_login import FixtureLogin
from .reviewed_http_sessions import ReviewedHttpSessions
from .workload_archive import rehearse_partial

PRODUCT = "mail_operations"
ROOT = "/api/v1/" + PRODUCT
SIZE = 512
OLD_TERMINAL = 32
STAMP = datetime(2026, 1, 1, tzinfo=timezone.utc)
READ = "mail.queue.read"
REQUEST = "mail.queue.review"
APPROVE = "mail.queue.approve"


def not_used(*args, **kwargs):
    raise AssertionError("Unrelated provider or mailbox operation invoked")


def intent(snap, i):
    return dict(snapshot_id=str(snap), queue_id=f"{i:05X}",
                action="delete" if i % 2 else "retry")


def decision(i):
    return "rejected" if i % 2 else "approved"


def current(i):
    return decision(i) if i >= SIZE - OLD_TERMINAL else "pending"


def seed(engine, tenants, snapshots, requesters, reviewers):
    m.initialize(engine)
    reviews, audits = [], []
    for tenant, snap, requester, reviewer in zip(tenants, snapshots, requesters, reviewers, strict=True):
        for i in range(SIZE):
            row = intent(snap, i)
            instant = STAMP + timedelta(seconds=i)
            reviews.append(dict(tenant_id=tenant, snapshot_id=snap,
                                queue_id=row["queue_id"], action=row["action"],
                                actor=requester, created_at=instant))
            audits.append(dict(id=uuid4(), tenant_id=tenant, actor=requester,
                               action="queue.review." + row["action"], resource=row["queue_id"],
                               created_at=instant))
            if current(i) != "pending":
                audits.append(dict(id=uuid4(), tenant_id=tenant, actor=reviewer,
                                   action="queue." + current(i),
                                   resource=f"{snap}/{row['queue_id']}/{row['action']}",
                                   created_at=instant + timedelta(seconds=1)))
    with engine.begin() as db:
        db.execute(m.Account.__table__.insert(), [{"tenant_id": tenant} for tenant in tenants])
        db.execute(m.MailNode.__table__.insert(), [
            dict(id=uuid4(), tenant_id=tenant, hostname=f"fixture-{lane}.invalid",
                 role="fixture", status="offline", smtp_ready=False, imap_ready=False,
                 tls_ready=False, backup_ready=False)
            for lane, tenant in enumerate(tenants)])
        db.execute(m.QueueReview.__table__.insert(), reviews)
        db.execute(m.Audit.__table__.insert(), audits)


def check(response, status=200):
    assert response.status_code == status, response.status_code
    if status == 200:
        assert "no-store" in response.headers["cache-control"]
    return response.json()


def exercise(*, secured, reverse, native_http_login=False):
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored, auth, cross = [fresh("queue_recovery_" + n) for n in
                                         ("source", "restore", "auth", "cross")]
        for engine in (source, restored, auth, cross):
            stack.callback(engine.dispose)
        tenants, snapshots, requesters, reviewers, readers = [[uuid4(), uuid4()] for _ in range(5)]
        if native_http_login:
            # Unlike FixtureLogin, ReviewedHttpSessions connects to an
            # already explicitly provisioned authority. This auth engine is
            # freshly created in the private disposable cluster above.
            assert auth.url.host == "127.0.0.1" and auth.url.database == "queue_recovery_auth"
            initialize_login(auth, PRODUCT)
            fixture_login = ReviewedHttpSessions(PRODUCT, auth, secured=secured)
        else:
            fixture_login = FixtureLogin(PRODUCT, auth, secured=secured)
        login = fixture_login.login
        initialize_login(cross, "domains")
        foreign_login = ProductLogin("domains", cross)
        tokens, actors = [], []
        for lane, tenant in enumerate(tenants):
            for label, actor, rights in (
                ("requester", requesters[lane], [READ, REQUEST, APPROVE]),
                ("reviewer", reviewers[lane], [READ, APPROVE]),
                ("reader", readers[lane], [READ, APPROVE]),
            ):
                actors.append((tenant, actor, label, rights))
        actors.append((tenants[0], uuid4(), "read-only", [READ]))
        native_actors = []
        for tenant, actor, label, rights in actors:
            if native_http_login:
                password = token_urlsafe(24)
                login.provision(str(tenant), str(actor), label, rights, password=password)
                fixture_login.enroll(tenant, actor)
                native_actors.append((tenant, actor, label, password, rights))
            else:
                tokens.append(fixture_login.provision_and_sign_in(tenant, actor, label, rights))
        limited = tokens.pop() if not native_http_login else None
        foreign_password = token_urlsafe(24)
        foreign_login.provision(str(tenants[0]), str(reviewers[0]), "foreign", [READ, APPROVE],
                                password=foreign_password)
        cross_token = foreign_login.local(str(tenants[0]), "foreign", foreign_password)["token"]
        def logout():
            if not native_http_login:
                for token in [*tokens, limited]:
                    login.logout(token)
                    assert login.resolve(token) is None
            else:
                # Each real loopback login context must already have issued
                # its own signed-out response and verified resolver denial.
                for token in tokens:
                    assert login.resolve(token) is None
                if limited is not None:
                    assert login.resolve(limited) is None
            foreign_login.logout(cross_token)
            assert foreign_login.resolve(cross_token) is None
        stack.callback(logout)

        seed(source, tenants, snapshots, requesters, reviewers)
        before = snapshot(source)
        partial = rehearse_partial(fresh, pg, source, "queue_recovery", PRODUCT, "audit", before)
        pg("pg_dump", "-Fc", "--schema=mail_operations", "-f", "queue-workload.dump",
           "queue_recovery_source")
        pg("pg_restore", "-e", "-1", "-d", "queue_recovery_restore", "queue-workload.dump")
        assert snapshot(restored) == before
        assert len(before[(PRODUCT, "queue_reviews")]) == 2 * SIZE
        assert len(before[(PRODUCT, "audit")]) == 2 * (SIZE + OLD_TERMINAL)
        with restored.begin() as db:
            db.exec_driver_sql("REVOKE CONNECT ON DATABASE queue_recovery_cross FROM PUBLIC")
        runtime = stack.enter_context(restricted_queue(restored))
        with runtime.connect() as db:
            for database in ("queue_recovery_cross", partial):
                assert db.scalar(text("SELECT has_database_privilege(current_user, :name, 'CONNECT')"),
                                 {"name": database}) is False
        down = Event()
        provider_checks, provider_attempts = [], []
        def queue(tenant):
            assert tenant in tenants
            unavailable = down.is_set()
            provider_attempts.append((tenant, unavailable))
            if unavailable:
                raise OSError("Synthetic provider unavailable")
            provider_checks.append(tenant)
            return QueueSnapshot(tenant, snapshots[tenants.index(tenant)],
                                 tuple(f"{i:05X}" for i in range(SIZE)))
        def application(*, licensed=True):
            app = create_app(verify=login, service=Operations(sessionmaker(runtime),
                            not_used, not_used, not_used, "unused.invalid", "unused.invalid",
                            queue=queue, signing_key=not_used))
            ProductLicenses(PRODUCT, {"fixture": {PRODUCT: ["read", "request", "decide"]}},
                [Subscription(str(org), "fixture", "active", 0, int(time()) + 1800 if licensed else 1)
                 for org in tenants], required={READ: "read", REQUEST: "request",
                                                APPROVE: "decide"}).install(app)
            return app
        origin = stack.enter_context(_loopback(application()))
        if native_http_login:
            signed = [stack.enter_context(fixture_login.acting(origin, *actor))
                      for actor in native_actors]
            clients, reader_only = signed[:-1], signed[-1]
            tokens = [client.headers["Authorization"].removeprefix("Bearer ") for client in clients]
            limited = reader_only.headers["Authorization"].removeprefix("Bearer ")
            assert len(set([*tokens, limited])) == len(actors)
        else:
            clients = [stack.enter_context(Client(base_url=origin, trust_env=False, timeout=10,
                       headers={"Authorization": "Bearer " + token})) for token in tokens]
        def path(lane):
            return f"{ROOT}/tenants/{tenants[lane]}/queue/reviews"
        def url(lane, i, suffix):
            row = intent(snapshots[lane], i)
            return f"{path(lane)}/{row['snapshot_id']}/{row['queue_id']}/{row['action']}/{suffix}"
        def state(lane, i, status):
            return {**intent(snapshots[lane], i), "tenant_id": str(tenants[lane]),
                    "status": status, "dispatched": False}
        with Client(base_url=origin, trust_env=False) as other:
            check(other.get(url(0, 0, "status")), 401)
            check(other.get(url(0, 0, "status"), headers={"Authorization": "Bearer " + cross_token}), 401)
        check(clients[1].get(url(1, 0, "status")), 403)
        check(clients[0].get(url(0, 0, "status")), 403)
        foreign = intent(snapshots[1], 0)
        check(clients[1].post(path(0) + "/decision", json=foreign | {"decision": "approved"}), 404)
        with Client(base_url=origin, trust_env=False,
                    headers={"Authorization": "Bearer " + limited}) as reader_only:
            check(reader_only.get(url(0, 0, "status")), 403)
            check(reader_only.get(url(0, 0, "receipt")), 403)
        with _loopback(application(licensed=False)) as expired:
            with Client(base_url=expired, trust_env=False,
                        headers={"Authorization": "Bearer " + tokens[1]}) as client:
                check(client.get(url(0, 0, "status")), 403)
                check(client.post(path(0) + "/decision",
                                  json=intent(snapshots[0], 0) | {"decision": "approved"}), 403)
        assert not provider_attempts and snapshot(restored) == before

        def write(lane, i):
            requester, reviewer = clients[lane*3:lane*3+2]
            row = intent(snapshots[lane], i)
            started = perf_counter()
            assert check(reviewer.get(url(lane, i, "status"))) == state(lane, i, "pending")
            assert check(requester.get(url(lane, i, "receipt"))) == state(lane, i, "pending")
            assert check(reviewer.post(path(lane) + "/decision",
                          json=row | {"decision": decision(i)})) == {
                              "status": decision(i), "dispatched": False}
            assert check(reviewer.get(url(lane, i, "status"))) == state(lane, i, decision(i))
            assert check(requester.get(url(lane, i, "receipt"))) == state(lane, i, decision(i))
            return (perf_counter() - started) * 1000

        def read(lane, index):
            reader = clients[lane*3+2]
            for i in reader_indices(index, lane, SIZE):
                started = perf_counter()
                assert check(reader.get(url(lane, i, "status"))) == state(lane, i, current(i))
                yield (perf_counter() - started) * 1000

        writes, reads = measure_batches(write, read, reverse=reverse)
        expected = {(str(org), str(snap), intent(snap, i)["queue_id"]):
                    (str(reviewer), decision(i))
                    for org, snap, reviewer in zip(tenants, snapshots, reviewers, strict=True)
                    for i in range(ROUNDS)}
        final = snapshot(restored)
        assert len(compare(before, final, expected)) == 2 * ROUNDS
        assert len(provider_checks) == len(provider_attempts) == 2 * ROUNDS
        down.set()
        # Same terminal decision is safe and persistent even after losing the
        # simulated provider; conflicting decisions and pending new decisions
        # remain refused. GET receipts never contact transport.
        for lane in range(2):
            requester, reviewer = clients[lane*3:lane*3+2]
            for i in range(ROUNDS):
                row = intent(snapshots[lane], i)
                assert check(requester.get(url(lane, i, "receipt"))) == state(lane, i, decision(i))
                assert check(reviewer.post(path(lane) + "/decision",
                              json=row | {"decision": decision(i)})) == {
                                  "status": decision(i), "dispatched": False}
                check(reviewer.post(path(lane) + "/decision",
                      json=row | {"decision": "approved" if decision(i) == "rejected" else "rejected"}), 409)
            assert len(provider_attempts) == 2 * ROUNDS + lane
            check(reviewer.post(path(lane) + "/decision",
                  json=intent(snapshots[lane], ROUNDS) | {"decision": "approved"}), 503)
            assert provider_attempts[-1] == (tenants[lane], True)
        assert len(provider_checks) == 2 * ROUNDS
        assert len(provider_attempts) == 2 * ROUNDS + len(tenants)
        assert snapshot(source) == before and snapshot(restored) == final
        report = evidence(writes, reads, reverse=reverse, secured=secured)
        report.update(product=PRODUCT, tenants=2, seeded_per_tenant=SIZE,
                      actual_native_http_login=native_http_login,
                      old_terminal_per_tenant=OLD_TERMINAL, expected_new_decisions=len(expected),
                      recovered_receipts=len(expected), queue_provider_checks=len(provider_checks),
                      simulated_outage_attempts=len(provider_attempts) - len(provider_checks),
                      enrolled_actors=len(tokens)+1 if secured else 0, incomplete_archive_rejected=True)
        print(json.dumps(report, sort_keys=True), flush=True)
        assert report["within_bounds"]


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native-http-login", action="store_true",
                        help="Use real native login/session/logout HTTP for each synthetic actor")
    args = parser.parse_args()
    for secured in (False, True):
        for reverse in (False, True):
            exercise(secured=secured, reverse=reverse, native_http_login=args.native_http_login)
