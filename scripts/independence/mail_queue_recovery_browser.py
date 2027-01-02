"""Review, separately decide and reopen the saved receipt after two lost replies.

All PostgreSQL stores, users, queue snapshots and provider events are synthetic.
No transport, live queue, actual delivery, deletion or production data.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack
from pathlib import Path
from secrets import token_hex, token_urlsafe
from threading import Barrier, Event
from time import time
from uuid import uuid4

from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from httpx import Client
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from ithute_mail_operations import create_app, storage as m
from ithute_mail_operations.service import Operations, QueueSnapshot
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize as initialize_login

from .browser_controls import (
    enter_field, reply, require_visible_review, run_local, sign_in, sign_out,
    track_compiled_fonts, verify_compiled_fonts,
)
from .mail_queue_review_delta import review_delta
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .reviewed_http_sessions import ReviewedHttpSessions

PRODUCT = "mail_operations"
ROOT = "/api/v1/" + PRODUCT
BUILD = Path(__file__).resolve().parents[2] / "products/mail_operations/frontend/build/web"
KEY = "AB123"


@contextmanager
def restricted_queue(restored):
    secret = token_hex(32)
    role = "mail_review_fixture"
    with restored.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{secret}'")
        db.exec_driver_sql("REVOKE CONNECT ON DATABASE queue_recovery_source, queue_recovery_auth FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE queue_recovery_restore TO {role}")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA mail_operations TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA mail_operations TO {role}")
        db.exec_driver_sql(f"GRANT INSERT ON mail_operations.queue_reviews, mail_operations.audit TO {role}")
        # Tenant locks use the sole account column; this does not authorize
        # edits to immutable review/audit or mailbox/node history.
        db.exec_driver_sql(f"GRANT UPDATE (tenant_id) ON mail_operations.accounts TO {role}")
    actor = create_engine(restored.url.set(username=role, password=secret), hide_parameters=True)
    try:
        with actor.connect() as db:
            assert db.scalar(text("SELECT current_user")) == role
            assert db.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user")) is False
            for table in ("queue_reviews", "audit", "mailboxes", "mail_nodes"):
                for operation in ("UPDATE", "DELETE", "TRUNCATE"):
                    assert db.scalar(text("SELECT has_table_privilege(current_user, :table, :operation)"),
                                     {"table": "mail_operations." + table, "operation": operation}) is False
            for database in ("queue_recovery_source", "queue_recovery_auth"):
                assert db.scalar(text("SELECT has_database_privilege(current_user, :database, 'CONNECT')"),
                                 {"database": database}) is False
            assert db.scalar(text("SELECT has_schema_privilege(current_user, 'mail_operations', 'CREATE')")) is False
        with actor.begin() as db:
            for statement in (
                "DELETE FROM mail_operations.queue_reviews WHERE false",
                "UPDATE mail_operations.audit SET action=action WHERE false",
                "UPDATE mail_operations.mail_nodes SET status=status WHERE false",
            ):
                try:
                    with db.begin_nested():
                        db.exec_driver_sql(statement)
                except DBAPIError as exc:
                    assert exc.orig.sqlstate == "42501"
                else:
                    raise AssertionError("Unexpected immutable history write permission")
        yield actor
    finally:
        actor.dispose()


@contextmanager
def fixture(source, restored, auth, pg, *, browser, secured=False):
    tenant, foreign, requester, reviewer, foreign_actor, old_id, current_id = (uuid4() for _ in range(7))
    m.initialize(source)
    initialize_login(auth, PRODUCT)
    if browser:
        assert not secured
        native_sessions = None
        login = ProductLogin(PRODUCT, auth)
    else:
        native_sessions = ReviewedHttpSessions(PRODUCT, auth, secured=secured)
        login = native_sessions.login
    rights = {
        "operator": (tenant, requester, ["mail.queue.read", "mail.queue.review", "mail.queue.approve"]),
        "reviewer": (tenant, reviewer, ["mail.queue.read", "mail.queue.approve"]),
        "foreign": (foreign, foreign_actor, ["mail.queue.read", "mail.queue.review", "mail.queue.approve"]),
        "reader": (tenant, uuid4(), ["mail.queue.read"]),
    }
    passwords = {label: token_urlsafe(24) for label in rights}
    for label, (org, actor, permissions) in rights.items():
        login.provision(str(org), str(actor), label, permissions, password=passwords[label])
        if native_sessions is not None:
            native_sessions.enroll(org, actor)
    with sessionmaker(source).begin() as db:
        db.add_all(m.Account(tenant_id=org) for org in (tenant, foreign))
        db.flush()
        for org in (tenant, foreign):
            db.add(m.MailNode(tenant_id=org, hostname="synthetic.invalid",
                role="fixture", status="offline", smtp_ready=False, imap_ready=False,
                tls_ready=False, backup_ready=False))

    snapshots = {tenant: old_id, foreign: current_id}
    down = Event()
    queue_reads = []
    lost = []

    def queue(org):
        if down.is_set():
            raise AssertionError("Saved receipt or terminal replay consulted the unavailable queue")
        queue_reads.append(org)
        return QueueSnapshot(org, snapshots[org], (KEY,))

    def unused(*args, **kwargs):
        raise AssertionError("Unrelated mail operation invoked")

    scope = f"{ROOT}/tenants/{tenant}"
    path = scope + "/queue/reviews"
    foreign_path = f"{ROOT}/tenants/{foreign}/queue/reviews"
    intent = dict(snapshot_id=str(current_id), queue_id=KEY, action="retry")
    older = dict(snapshot_id=str(old_id), queue_id=KEY, action="delete")

    def reference(root, review, suffix):
        return f"{root}/{review['snapshot_id']}/{review['queue_id']}/{review['action']}/{suffix}"

    def expected(org, review, status):
        return {**review, "tenant_id": str(org), "status": status, "dispatched": False}

    def application(engine, *, lose=False, expired=False):
        instance = create_app(verify=login, service=Operations(
            sessionmaker(engine), unused, unused, unused,
            "unused.invalid", "unused.invalid", queue=queue,
        ))
        ProductLicenses(PRODUCT, {"fixture": {PRODUCT: ["read", "request", "decide"]}},
            [Subscription(str(org), "fixture", "active", 0, 2 if expired else int(time()) + 900)
             for org in (tenant, foreign)],
            required={"mail.queue.read": "read", "mail.queue.review": "request",
                      "mail.queue.approve": "decide"}).install(instance)
        if lose:
            @instance.middleware("http")
            async def lose_response(request, call_next):
                response = await call_next(request)
                if request.method == "POST" and response.status_code == 200:
                    if request.url.path == path + "/request" and "request" not in lost:
                        lost.append("request")
                        return JSONResponse({"detail": "Synthetic unavailable request reply"}, 503)
                    if request.url.path == path + "/decision" and "decision" not in lost:
                        lost.append("decision")
                        down.set()
                        return JSONResponse({"detail": "Synthetic unavailable decision reply"}, 503)
                return response
        return instance

    @contextmanager
    def acting(origin, label):
        org, actor, permissions = rights[label]
        if native_sessions is not None:
            with native_sessions.acting(origin, org, actor, label, passwords[label], permissions) as client:
                yield client
            return
        token = login.local(str(org), label, passwords[label])["token"]
        try:
            with Client(base_url=origin, trust_env=False, follow_redirects=False,
                        headers={"Authorization": "Bearer " + token}) as client:
                yield client
        finally:
            login.logout(token)
            assert login.resolve(token) is None

    with _loopback(application(source)) as origin:
        with acting(origin, "operator") as client:
            for _ in range(2):
                response = client.post(path + "/request", json=older)
                assert response.status_code == 200 and response.json() == expected(tenant, older, "pending")
            assert client.post(path + "/decision", json={**older, "decision": "approved"}).status_code == 403
        with acting(origin, "reviewer") as client:
            assert client.post(path + "/decision", json={**older, "decision": "rejected"}).status_code == 200
        with acting(origin, "foreign") as client:
            response = client.post(foreign_path + "/request", json=intent)
            assert response.status_code == 200 and response.json() == expected(foreign, intent, "pending")

    snapshots[tenant] = current_id
    pg("pg_dump", "-Fc", "--schema=mail_operations", "-f", "queue-recovery.dump", "queue_recovery_source")
    pg("pg_restore", "-e", "-1", "-d", "queue_recovery_restore", "queue-recovery.dump")
    original = snapshot(source)
    assert snapshot(restored) == original

    with restricted_queue(restored) as runtime:
        count = len(queue_reads)
        with _loopback(application(runtime, expired=True)) as origin:
            with acting(origin, "operator") as client:
                assert client.post(path + "/request", json=intent).status_code == 403
                assert client.get(reference(path, older, "receipt")).status_code == 403
            with acting(origin, "reviewer") as client:
                assert client.get(reference(path, older, "status")).status_code == 403
        assert len(queue_reads) == count and snapshot(restored) == original
        instance = application(runtime, lose=True)
        if browser:
            verify_compiled_fonts(BUILD)
            instance.mount("/", StaticFiles(directory=BUILD, html=True))
        with _loopback(instance) as origin:
            # Late audit constraint failure must roll back the new request.
            with restored.begin() as db:
                db.exec_driver_sql(
                    "ALTER TABLE mail_operations.audit ADD CONSTRAINT reject_fixture_request "
                    f"CHECK (action <> 'queue.review.retry' OR tenant_id <> '{tenant}'::uuid)"
                )
            try:
                with acting(origin, "operator") as client:
                    assert client.post(path + "/request", json=intent).status_code == 409
                    assert client.get(reference(path, intent, "receipt")).status_code == 404
                assert snapshot(restored) == original and not lost
            finally:
                with restored.begin() as db:
                    db.exec_driver_sql("ALTER TABLE mail_operations.audit DROP CONSTRAINT reject_fixture_request")
            for label in ("reader", "foreign", "reviewer"):
                with acting(origin, label) as client:
                    assert client.post(path + "/request", json=intent).status_code == 403
                    assert client.get(reference(path, intent, "receipt")).status_code == 403

            def prove_decision_rollback():
                pending = snapshot(restored)
                assert review_delta(original, pending, requests=1, decisions=0) == 1
                assert lost == ["request"]
                with acting(origin, "operator") as client:
                    assert client.post(path + "/decision", json={**intent, "decision": "approved"}).status_code == 403
                    assert client.get(reference(path, intent, "status")).status_code == 403
                with restored.begin() as db:
                    db.exec_driver_sql(
                        "ALTER TABLE mail_operations.audit ADD CONSTRAINT reject_fixture_decision "
                        f"CHECK (action <> 'queue.approved' OR tenant_id <> '{tenant}'::uuid)"
                    )
                try:
                    with acting(origin, "reviewer") as client:
                        assert client.post(path + "/decision", json={**intent, "decision": "approved"}).status_code == 409
                        response = client.get(reference(path, intent, "status"))
                        assert response.status_code == 200 and response.json() == expected(tenant, intent, "pending")
                    assert snapshot(restored) == pending and lost == ["request"]
                finally:
                    with restored.begin() as db:
                        db.exec_driver_sql("ALTER TABLE mail_operations.audit DROP CONSTRAINT reject_fixture_decision")

            def verify():
                assert lost == ["request", "decision"] and down.is_set()
                saved = snapshot(restored)
                count = len(queue_reads)
                assert review_delta(original, saved, requests=1, decisions=1) == 2
                with acting(origin, "operator") as client:
                    for review, status in ((intent, "approved"), (older, "rejected")):
                        response = client.get(reference(path, review, "receipt"))
                        assert response.status_code == 200 and response.json() == expected(tenant, review, status)
                        assert "no-store" in response.headers["cache-control"]
                    assert client.get(reference(path, {**intent, "action": "delete"}, "receipt")).status_code == 404
                with acting(origin, "reviewer") as client:
                    assert client.get(reference(path, intent, "receipt")).status_code == 403
                    response = client.get(reference(path, intent, "status"))
                    assert response.status_code == 200 and response.json() == expected(tenant, intent, "approved")
                    # Explicit native API repeat is idempotent, never a second
                    # browser decision or an external queue action.
                    replay = client.post(path + "/decision", json={**intent, "decision": "approved"})
                    assert replay.status_code == 200 and replay.json() == {"status": "approved", "dispatched": False}
                    assert client.post(path + "/decision", json={**intent, "decision": "rejected"}).status_code == 409
                ready = Barrier(4)
                def replay_once(decision):
                    with acting(origin, "reviewer") as client:
                        ready.wait(timeout=10)
                        response = client.post(path + "/decision", json={**intent, "decision": decision})
                        if decision == "approved":
                            assert response.status_code == 200
                            assert response.json() == {"status": "approved", "dispatched": False}
                        else:
                            assert response.status_code == 409
                # Concurrent explicit native replays must preserve the original
                # committed terminal decision even while the queue is unavailable.
                with ThreadPoolExecutor(max_workers=4) as workers:
                    list(workers.map(replay_once, ("approved", "rejected", "approved", "rejected")))
                with acting(origin, "foreign") as client:
                    assert client.get(reference(path, intent, "status")).status_code == 403
                    response = client.get(reference(foreign_path, intent, "receipt"))
                    assert response.status_code == 200 and response.json() == expected(foreign, intent, "pending")
                with sessionmaker(restored)() as db:
                    row = db.get(m.QueueReview, (tenant, current_id, KEY))
                    assert row.actor == requester and row.action == "retry"
                    events = db.scalars(select(m.Audit).where(m.Audit.tenant_id == tenant)).all()
                    assert {(event.action, event.actor) for event in events} == {
                        ("queue.review.delete", requester), ("queue.rejected", reviewer),
                        ("queue.review.retry", requester), ("queue.approved", reviewer),
                    }
                    assert len(events) == 4
                    assert len(db.scalars(select(m.QueueReview)).all()) == 3
                assert len(queue_reads) == count and snapshot(source) == original and snapshot(restored) == saved

            if browser:
                yield origin, str(tenant), login, passwords, intent, prove_decision_rollback, verify
            else:
                def native_drive():
                    # Same real review/request/decision and receipt endpoints
                    # as the compiled operator, without a browser or assets.
                    with acting(origin, "operator") as client:
                        queued = client.get(scope + "/queue")
                        assert queued.status_code == 200
                        assert queued.json() == {"snapshot_id": str(current_id), "deferred": [KEY]}
                        response = client.post(path + "/request", json=intent)
                        assert response.status_code == 503 and lost == ["request"]
                        saved = client.get(reference(path, intent, "receipt"))
                        assert saved.status_code == 200 and saved.json() == expected(tenant, intent, "pending")
                        assert "no-store" in saved.headers["cache-control"]
                    prove_decision_rollback()
                    with acting(origin, "reviewer") as client:
                        loaded = client.get(path)
                        assert loaded.status_code == 200 and loaded.json() == [intent]
                        response = client.post(path + "/decision", json={**intent, "decision": "approved"})
                        assert response.status_code == 503 and lost == ["request", "decision"]
                        saved = client.get(reference(path, intent, "status"))
                        assert saved.status_code == 200 and saved.json() == expected(tenant, intent, "approved")
                        assert "no-store" in saved.headers["cache-control"]
                    # Existing verifier reopens receipts using fresh sign-ins,
                    # compares every original/restored table and checks races.
                    verify()
                yield native_drive


def exercise(page, origin, tenant, login, passwords, intent, prove_rollback, verify):
    page.set_viewport_size({"width": 360, "height": 1500})
    fonts_loaded = track_compiled_fonts(page, origin)
    path = f"{ROOT}/tenants/{tenant}/queue/reviews"
    receipt = f"{path}/{intent['snapshot_id']}/{KEY}/retry/receipt"
    status = f"{path}/{intent['snapshot_id']}/{KEY}/retry/status"
    button = lambda label: page.get_by_role("button", name=label, exact=True)
    fields = page.locator("flt-semantics input, flt-semantics textarea")

    def login_as(label):
        token = sign_in(page, origin, ROOT, tenant, passwords[label], login, username=label)
        fonts_loaded()
        return token

    def check_body(response, expected_state):
        assert response.status == 200
        assert response.json() == {**intent, "tenant_id": tenant, "status": expected_state, "dispatched": False}
        assert "no-store" in response.headers["cache-control"]

    token = login_as("operator")
    button("Check queue ID").wait_for()
    enter_field(page, fields.first, KEY, obscured=False)
    with reply(page, origin, f"{ROOT}/tenants/{tenant}/queue", "GET") as checked:
        button("Check queue ID").click()
    assert checked.value.status == 200
    assert checked.value.json() == {"snapshot_id": intent["snapshot_id"], "deferred": [KEY]}
    button("Request retry review").click()
    require_visible_review(page, button("Confirm request"), (
        "Check queue request details", f"Queue request review: retry · {KEY}",
    ))
    with reply(page, origin, path + "/request", "POST") as requested:
        button("Confirm request").click()
    assert requested.value.status == 503 and requested.value.request.post_data_json == intent
    button("Check saved request").wait_for()
    assert not button("Confirm request").count()
    with reply(page, origin, receipt, "GET") as pending:
        button("Check saved request").click()
    check_body(pending.value, "pending")
    sign_out(page, origin, ROOT, token, login)
    prove_rollback()

    token = login_as("reviewer")
    with reply(page, origin, path, "GET") as loaded:
        button("Load queue reviews").click()
    assert loaded.value.status == 200 and loaded.value.json() == [intent]
    button("Approve Retry delivery for " + KEY).click()
    require_visible_review(page, button("Confirm approval"), (
        "Check queue decision details", f"Queue decision review: approved · retry · {KEY}",
    ))
    with reply(page, origin, path + "/decision", "POST") as decided:
        button("Confirm approval").click()
    assert decided.value.status == 503
    assert decided.value.request.post_data_json == {**intent, "decision": "approved"}
    button("Check saved decision").wait_for()
    assert not button("Confirm approval").count()
    with reply(page, origin, status, "GET") as checked:
        button("Check saved decision").click()
    check_body(checked.value, "approved")
    sign_out(page, origin, ROOT, token, login)

    # Fresh sign-in recovery uses the exact retained tuple, no queue access.
    for label, endpoint, first_field, mode in (
        ("operator", receipt, 1, "request"), ("reviewer", status, 0, "decision"),
    ):
        token = login_as(label)
        button(f"Recover {mode} by reference").click()
        button("Find exact saved review").wait_for()
        enter_field(page, fields.nth(first_field), intent["snapshot_id"], obscured=False)
        enter_field(page, fields.nth(first_field + 1), KEY, obscured=False)
        with reply(page, origin, endpoint, "GET") as recovered:
            button("Find exact saved review").click()
        check_body(recovered.value, "approved")
        require_visible_review(page, button("Close saved review"), (
            "Recorded queue review", f"Recorded queue status: approved · retry · {KEY}",
        ))
        assert not button("Confirm request").count() and not button("Confirm approval").count()
        sign_out(page, origin, ROOT, token, login)
    fonts_loaded()
    verify()


def run(browser=True, *, secured=False):
    if not __debug__:
        raise RuntimeError("Assertions required")
    if browser:
        assert not secured  # the unchanged compiled fixture uses local passwords
    with disposable() as (fresh, pg), ExitStack() as stack:
        engines = [fresh("queue_recovery_" + name) for name in ("source", "restore", "auth")]
        for engine in engines:
            stack.callback(engine.dispose)
        with fixture(*engines, pg, browser=browser, secured=secured) as args:
            if browser:
                run_local(ROOT, args, exercise, [200, 503, 200, 200, 503, 200, 200, 200, 200, 200])
            else:
                args()
    print("Mail Operations recovered both exact committed replies, separate roles and restored state; no dispatch")
    if not browser:
        print(f"Native HTTP queue recovery, optional Security={secured}, complete restored/source reconciliation passed")


if __name__ == "__main__":
    run()
