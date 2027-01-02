"""Composite synthetic Mail Operations/identity recovery; no transport or live actions.

Only disposable() creates DBs. The short-lived custom archive remains inside its
private temporary directory. Clear sessions before capture; no password,
plaintext factor, token, dump or fixture record is printed or committed.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from pathlib import Path
from datetime import datetime, timezone
from hashlib import sha256
from secrets import token_hex, token_urlsafe
from threading import Barrier
from time import time
from unittest.mock import patch
from uuid import uuid4

from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from httpx import Client
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from ithute_mail_operations import create_app, storage as m
from ithute_mail_operations.service import Domain, Operations, Package
from ithute_shared.licensing import ProductLicenses, Subscription
from .fixture_login import configured_fixture_login
from ithute_shared.login import initialize as init_login
from ithute_shared.security import ProductSecurity, initialize as init_security
from .mailbox_state_delta import reconcile
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .workload_archive import validate_partial_snapshot

PRODUCT = "mail_operations"
QUOTA = 1024**3
SOURCE, RESTORE, PARTIAL = "mailbox_state_source", "mailbox_state_restore", "mailbox_state_incomplete"


def restricted(restored, *, secured):
    """Two local roles, no cross-schema authority and no source access."""
    grants = {
        "mailbox_fixture_service": [
            "GRANT USAGE ON SCHEMA mail_operations TO {role}",
            "GRANT SELECT ON ALL TABLES IN SCHEMA mail_operations TO {role}",
            "GRANT UPDATE (tenant_id) ON mail_operations.accounts TO {role}",
            "GRANT UPDATE (status, display_name, quota_bytes, updated_at) ON mail_operations.mailboxes TO {role}",
            "GRANT UPDATE (revision, status) ON mail_operations.pending_sync TO {role}",
            "GRANT INSERT ON mail_operations.audit TO {role}",
        ],
        "mailbox_fixture_login": [
            "GRANT USAGE ON SCHEMA product_login TO {role}",
            "GRANT SELECT ON ALL TABLES IN SCHEMA product_login TO {role}",
            "GRANT UPDATE (failures, retry) ON product_login.accounts TO {role}",
            "GRANT INSERT, DELETE ON product_login.sessions TO {role}",
            "GRANT UPDATE (expires) ON product_login.sessions TO {role}",
        ],
    }
    if secured:
        grants["mailbox_fixture_login"] += [
            "GRANT INSERT ON product_login.security_events TO {role}",
            "GRANT USAGE ON SEQUENCE product_login.security_events_id_seq TO {role}",
            "GRANT INSERT, DELETE ON product_login.security_devices TO {role}",
            "GRANT UPDATE (last_step, failures, retry) ON product_login.security_factors TO {role}",
        ]
    roles = []
    with restored.begin() as db:
        db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {SOURCE}, {PARTIAL} FROM PUBLIC")
        for role, rules in grants.items():
            secret = token_hex(32)
            db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{secret}'")
            db.exec_driver_sql(f"GRANT CONNECT ON DATABASE {RESTORE} TO {role}")
            for rule in rules:
                db.exec_driver_sql(rule.format(role=role))
            roles.append(create_engine(restored.url.set(username=role, password=secret), hide_parameters=True))
    for role, forbidden, own in zip(roles, ("product_login", "mail_operations"), ("mail_operations", "product_login"), strict=True):
        with role.connect() as db:
            assert not db.scalar(text("SELECT rolsuper OR rolcreaterole OR rolcreatedb FROM pg_roles WHERE rolname=current_user"))
            for database in SOURCE, PARTIAL:
                assert not db.scalar(text("SELECT has_database_privilege(current_user,:db,'CONNECT')"), {"db": database})
            assert not db.scalar(text("SELECT has_schema_privilege(current_user,:schema,'USAGE')"), {"schema": forbidden})
            assert not db.scalar(text("SELECT has_schema_privilege(current_user,:schema,'CREATE')"), {"schema": own})
    with roles[0].connect() as db:
        assert not db.scalar(text("SELECT has_column_privilege(current_user,'mail_operations.mailboxes','password_hash','UPDATE')"))
        for table in ("mailboxes", "pending_sync", "audit", "queue_reviews"):
            for operation in ("DELETE", "TRUNCATE"):
                assert not db.scalar(text("SELECT has_table_privilege(current_user,:table,:operation)"), {"table": "mail_operations."+table, "operation": operation})
        assert not db.scalar(text("SELECT has_table_privilege(current_user,'mail_operations.audit','UPDATE')"))
    with roles[1].connect() as db:
        for column in ("tenant", "subject", "permissions", "digest", "salt", "active"):
            assert not db.scalar(text("SELECT has_column_privilege(current_user,'product_login.accounts',:c,'UPDATE')"), {"c": column})
    return roles


@contextmanager
def failed_audit(engine):
    # A failure after the desired-state edit has been flushed, in a fresh
    # restored fixture only. The normal service must roll back the entire unit.
    with engine.begin() as db:
        db.exec_driver_sql("CREATE FUNCTION mail_operations.fixture_audit_unavailable() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'synthetic mailbox audit unavailable'; END $$")
        db.exec_driver_sql("CREATE TRIGGER fixture_audit_unavailable AFTER INSERT ON mail_operations.audit FOR EACH STATEMENT EXECUTE FUNCTION mail_operations.fixture_audit_unavailable()")
    try:
        yield
    finally:
        with engine.begin() as db:
            db.exec_driver_sql("DROP TRIGGER fixture_audit_unavailable ON mail_operations.audit")
            db.exec_driver_sql("DROP FUNCTION mail_operations.fixture_audit_unavailable()")


def exercise(secured, *, browser=False):
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored, partial = [fresh(n) for n in (SOURCE, RESTORE, PARTIAL)]
        for engine in source, restored, partial:
            stack.callback(engine.dispose)
        m.initialize(source)
        init_login(source, PRODUCT)
        tenants, domains, writers, readers = [[uuid4(), uuid4()] for _ in range(4)]
        secrets, factors, tokens = {}, {}, {}
        domain_rows = {t: Domain(t, d, f"fixture-{i}.invalid", "verified", True)
                       for i, (t, d) in enumerate(zip(tenants, domains, strict=True))}
        unavailable, adapter_errors = set(), set()
        def lookup(tenant, domain):
            if tenant in adapter_errors:
                raise OSError("Synthetic domain adapter unavailable")
            value = domain_rows.get(tenant)
            return value if tenant not in unavailable and value and value.id == domain else None
        def package(tenant):
            return Package(tenant, tenant in tenants, 3, 4*QUOTA)
        # A fixed simulated password adapter; never connect to mailbox storage or transport.
        def fake_hash(value):
            return "fixture:" + sha256(value.encode()).hexdigest()
        def prohibited(*_):
            raise AssertionError("Unexpected queue or DNS adapter")
        def security(engine):
            return ProductSecurity(PRODUCT, engine, secret=lambda tenant, actor, ref:
                factors.get((tenant, actor)) if ref == "fixture-factor" else None) if secured else None
        if secured:
            import pyotp
            init_security(source, PRODUCT)
        initial = configured_fixture_login(PRODUCT, source, security=security(source))
        def sign_in(login, tenant, actor, username, *, instant):
            key = (str(tenant), str(actor))
            code = pyotp.TOTP(factors[key]).at(instant) if secured else None
            with patch("ithute_shared.security.time", return_value=instant):
                result = login.local(str(tenant), username, secrets[key], code=code)
            assert result is not None, "Synthetic scoped sign-in failed"
            token = result["token"]
            expected_rights = {"mail.read", "mail.manage"} if username == "writer" else {"mail.read"}
            grant = login.resolve(token)
            assert grant and grant.tenant == str(tenant) and grant.subject == str(actor)
            assert grant.permissions == frozenset(expected_rights)
            return token
        for tenant, writer, reader in zip(tenants, writers, readers, strict=True):
            for actor, username, rights in ((writer, "writer", ["mail.read", "mail.manage"]), (reader, "reader", ["mail.read"])):
                key = (str(tenant), str(actor))
                secrets[key] = token_urlsafe(24)
                initial.provision(*key, username, rights, password=secrets[key])
                if secured:
                    factors[key] = pyotp.random_base32()
                    initial.security.enroll(*key, "fixture-factor")
                tokens[key] = sign_in(initial, tenant, actor, username, instant=1_800_000_000)
        with source.begin() as db:
            db.execute(m.Account.__table__.insert(), [dict(tenant_id=t) for t in tenants])
            # Explicit prior unrelated records across every service table. Alias
            # and group stay inactive; no routing or delivery is performed.
            for lane, (tenant, domain, actor) in enumerate(zip(tenants, domains, writers, strict=True)):
                group, snap = uuid4(), uuid4()
                stamp = datetime(2026, 1, 1, tzinfo=timezone.utc)
                address = f"fixture-{lane}.invalid"
                db.execute(m.MailNode.__table__.insert(), dict(id=uuid4(), tenant_id=tenant,
                    hostname=f"node-{lane}.invalid", role="fixture", status="offline",
                    smtp_ready=False, imap_ready=False, tls_ready=False, backup_ready=False))
                db.execute(m.MailAlias.__table__.insert(), dict(id=uuid4(), tenant_id=tenant,
                    domain_id=domain, source_address=f"alias@{address}", destination_address=f"fixture@{address}",
                    active=False, created_by_user_id=actor))
                db.execute(m.DistributionGroup.__table__.insert(), dict(id=group, tenant_id=tenant,
                    domain_id=domain, local_part="group", address=f"group@{address}", active=False,
                    created_by_user_id=actor))
                db.execute(m.DistributionGroupMember.__table__.insert(), dict(id=uuid4(), group_id=group,
                    destination_address=f"fixture@{address}"))
                db.execute(m.QueueReview.__table__.insert(), dict(tenant_id=tenant, snapshot_id=snap,
                    queue_id="AB123", action="retry", actor=actor, created_at=stamp))
                db.execute(m.Audit.__table__.insert(), dict(id=uuid4(), tenant_id=tenant, actor=actor,
                    action="queue.review.retry", resource="AB123", created_at=stamp))
        def root(i):
            return f"/api/v1/{PRODUCT}/tenants/{tenants[i]}"
        def headers(token):
            return {"Authorization": "Bearer " + token}
        def check(response, expected=200):
            assert response.status_code == expected, (response.request.method, response.status_code)
            if expected in (200, 201):
                assert "no-store" in response.headers["cache-control"]
                result = response.json()
                assert "password" not in response.text and "fixture:" not in response.text
                return result
        lost, reviewed_lost = [], []
        def app(engine, login, *, lose=False, web=False, expired=False, disconnected=False):
            service = Operations(sessionmaker(engine), None if disconnected else lookup,
                                 None if disconnected else package, fake_hash,
                                 "gateway.invalid", "mail.invalid",
                                 queue=None if disconnected else prohibited,
                                 signing_key=None if disconnected else prohibited)
            result = create_app(verify=login, service=service)
            ProductLicenses(PRODUCT, {"fixture": {PRODUCT: ["read", "manage"]}},
                [Subscription(str(t), "fixture", "active", 0, 1 if expired else int(time())+1800) for t in tenants],
                required={"mail.read": "read", "mail.manage": "manage"}).install(result)
            if lose:
                @result.middleware("http")
                async def unavailable_reply(request, call_next):
                    reply = await call_next(request)
                    if request.method == "PATCH" and reply.status_code == 200:
                        lost.append(request.url.path)
                        return JSONResponse({"detail": "Synthetic unavailable reply"}, status_code=503)
                    if (request.method == "POST" and request.url.path.endswith("/mailboxes/desired-state")
                            and reply.status_code == 200 and (web or request.headers.get("X-Synthetic-Lost") == "1")):
                        reviewed_lost.append(request.url.path)
                        return JSONResponse({"detail": "Synthetic unavailable reply"}, status_code=503,
                                            headers={"Cache-Control": "private, no-store"})
                    return reply
            if web:
                build = Path(__file__).resolve().parents[2] / "products/mail_operations/frontend/build/web"
                result.mount("/", StaticFiles(directory=build, html=True), name="fixture-browser")
            return result
        def client(origin, lane, actor, grants):
            return stack.enter_context(Client(base_url=origin, trust_env=False, timeout=10,
                headers=headers(grants[str(tenants[lane]), str(actor)])))
        fixture_rows, peer_rows = [], []
        with _loopback(app(source, initial)) as origin:
            for lane, writer in enumerate(writers):
                with Client(base_url=origin, trust_env=False, timeout=10,
                            headers=headers(tokens[str(tenants[lane]), str(writer)])) as operator:
                    data = dict(domain_id=str(domains[lane]), local_part="fixture",
                               display_name=f"Fixture {lane}", password=token_urlsafe(24)+"Aa1!",
                               quota_bytes=QUOTA)
                    created = check(operator.post(root(lane)+"/mailboxes", json=data), 201)
                    url = root(lane)+"/mailboxes/"+created["id"]
                    assert created["status"] == "active" and created["sync"] == "pending"
                    suspended = check(operator.post(url+"/suspend"))
                    assert suspended == dict(created, status="suspended")
                    fixture_rows.append(suspended)
                    assert check(operator.get(url)) == suspended
                    peer = check(operator.post(root(lane)+"/mailboxes", json=dict(data,
                        local_part="peer", display_name=f"Peer fixture {lane}", password=token_urlsafe(24)+"Aa1!")), 201)
                    peer_url = root(lane)+"/mailboxes/"+peer["id"]
                    peer_rows.append(check(operator.post(peer_url+"/suspend")))
                    assert peer_rows[-1] == dict(peer, status="suspended")
        for token in tokens.values():
            initial.logout(token)
            assert initial.resolve(token) is None
        before = snapshot(source)
        assert all(rows for (schema, _), rows in before.items() if schema == PRODUCT)
        assert not before["product_login", "sessions"] and not before["product_login", "flows"]
        if secured:
            assert not before["product_login", "security_devices"]
        # No active session/flow or factor secret exists in this synthetic archive.
        pg("pg_dump", "-Fc", "--schema=mail_operations", "--schema=product_login",
           "--exclude-table-data=mail_operations.pending_sync", "-f", "mailbox-partial.dump", SOURCE)
        pg("pg_restore", "-e", "-1", "-d", PARTIAL, "mailbox-partial.dump")
        validate_partial_snapshot(before, snapshot(partial), ("mail_operations", "pending_sync"))
        pg("pg_dump", "-Fc", "--schema=mail_operations", "--schema=product_login", "-f", "mailbox-fixture.dump", SOURCE)
        pg("pg_restore", "-e", "-1", "-d", RESTORE, "mailbox-fixture.dump")
        assert snapshot(restored) == before and snapshot(source) == before
        service_db, login_db = restricted(restored, secured=secured)
        for db in service_db, login_db:
            stack.callback(db.dispose)
        recovered = configured_fixture_login(PRODUCT, login_db, security=security(login_db))
        assert all(recovered.resolve(token) is None for token in tokens.values())
        new_tokens = {}
        for lane, tenant in enumerate(tenants):
            for actor, username in ((writers[lane], "writer"), (readers[lane], "reader")):
                key = (str(tenant), str(actor))
                if secured:
                    assert recovered.security.enrolled(*key)
                    assert recovered.local(key[0], username, secrets[key]) is None
                    if username == "writer":
                        seed = factors.pop(key)
                        try:
                            with patch("ithute_shared.security.time", return_value=1_800_000_030):
                                assert recovered.local(key[0], username, secrets[key], code=pyotp.TOTP(seed).at(1_800_000_030)) is None
                        finally:
                            factors[key] = seed
                new_tokens[key] = sign_in(recovered, tenant, actor, username, instant=1_800_000_030)
        auth_now = snapshot(restored)
        assert auth_now["product_login", "accounts"] == before["product_login", "accounts"]
        if secured:
            assert not Counter(before["product_login", "security_events"]) - Counter(auth_now["product_login", "security_events"])
        origin = stack.enter_context(_loopback(app(service_db, recovered, lose=True)))
        for lane in range(2):
            row = fixture_rows[lane]
            url = root(lane)+"/mailboxes/"+row["id"]
            operator = client(origin, lane, writers[lane], new_tokens)
            reader = client(origin, lane, readers[lane], new_tokens)
            assert check(reader.get(url)) == row
            stable = snapshot(restored)
            check(reader.post(url+"/restore"), 403)
            cross = client(origin, 1-lane, writers[1-lane], new_tokens)
            check(cross.get(url), 403)
            check(cross.get(url.replace(str(tenants[lane]), str(tenants[1-lane]))), 404)
            unavailable.add(tenants[lane])
            check(operator.post(url+"/restore"), 404)
            unavailable.remove(tenants[lane])
            check(operator.patch(url, json={"quota_bytes": 5*QUOTA}), 409)
            assert snapshot(restored) == stable
            # Inject a late audit failure before any durable update. Do not
            # translate the real error into a successful or confirmed response.
            changes = {"display_name": f"Restored fixture {lane}", "quota_bytes": 2*QUOTA}
            with failed_audit(restored):
                check(operator.patch(url, json=changes), 500)
                assert check(reader.get(url)) == row
                assert snapshot(restored) == stable
            # One committed change and one unknown reply. Read exact state,
            # without issuing another PATCH to discover the result.
            check(operator.patch(url, json=changes), 503)
            assert check(reader.get(url)) == dict(row, **changes)
            changed = snapshot(restored)
            assert reconcile(stable, changed, mailbox_id=row["id"], tenant_id=str(tenants[lane]),
                actor_id=str(writers[lane]), action="mailbox.update", changes=changes) == 3
            assert snapshot(restored) == changed
            active = check(operator.post(url+"/restore"))
            assert active == dict(row, **changes, status="active")
            after = snapshot(restored)
            assert reconcile(changed, after, mailbox_id=row["id"], tenant_id=str(tenants[lane]),
                actor_id=str(writers[lane]), action="mailbox.restore", changes={"status": "active"}) == 4
            assert check(reader.get(url)) == active
            routes = check(reader.get(root(lane)+f"/domains/{domains[lane]}/routing-preview"))
            assert routes["published"] is False and set(routes["routes"]["transport"]) == {row["address"]}
            assert snapshot(restored) == after
        assert len(lost) == 2 and snapshot(source) == before
        # Two simultaneous quota increases in the same tenant would each fit
        # alone but cannot both fit together. The real tenant lock must make
        # exactly one durable change, not rely on sequential mock responses.
        race_origin = stack.enter_context(_loopback(app(service_db, recovered)))
        for lane in range(2):
            original = snapshot(restored)
            barrier = Barrier(2)
            candidates = [(fixture_rows[lane]["id"], 3*QUOTA, 5), (peer_rows[lane]["id"], 2*QUOTA, 3)]
            def contend(proposal):
                key, amount, revision = proposal
                with Client(base_url=race_origin, trust_env=False, timeout=10,
                            headers=headers(new_tokens[str(tenants[lane]), str(writers[lane])])) as contender:
                    barrier.wait(timeout=10)
                    reply = contender.patch(root(lane)+"/mailboxes/"+key, json={"quota_bytes": amount})
                    if reply.status_code == 200:
                        receipt = check(reply)
                        assert receipt["id"] == key and receipt["quota_bytes"] == amount
                    return reply.status_code, proposal
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(contend, candidates))
            assert sorted(status for status, _ in results) == [200, 409]
            key, amount, revision = next(value for status, value in results if status == 200)
            assert reconcile(original, snapshot(restored), mailbox_id=key,
                tenant_id=str(tenants[lane]), actor_id=str(writers[lane]), action="mailbox.update",
                changes={"quota_bytes": amount}) == revision
            with Client(base_url=race_origin, trust_env=False, timeout=10,
                        headers=headers(new_tokens[str(tenants[lane]), str(readers[lane])])) as reader:
                rows = check(reader.get(root(lane)+"/mailboxes"))
                assert len(rows) == 2 and sum(row["quota_bytes"] for row in rows) == 4*QUOTA
            assert snapshot(source) == before
        # Reviewed exact, revision-conditional transitions are tested on the
        # same restricted restored fixture, after the legacy quota race.
        # Explicitly absent adapters, on a separate assembly of the very same
        # restricted restored DB and native authority.
        absent_origin = stack.enter_context(_loopback(app(service_db, recovered, lose=True, disconnected=True)))
        for lane in range(2):
            operator = client(origin, lane, writers[lane], new_tokens)
            reader = client(origin, lane, readers[lane], new_tokens)
            cross = client(origin, 1-lane, writers[1-lane], new_tokens)
            path = root(lane)+"/mailboxes/desired-state"
            address = fixture_rows[lane]["address"]
            box = fixture_rows[lane]["id"]
            preview_path = path+"/preview"
            stable = snapshot(restored)
            absent = client(absent_origin, lane, writers[lane], new_tokens)
            absent_reader = client(absent_origin, lane, readers[lane], new_tokens)
            absent_cross = client(absent_origin, 1-lane, writers[1-lane], new_tokens)
            item_path = root(lane)+"/mailboxes/"+box
            assert check(absent_reader.get(item_path)) == check(reader.get(item_path))
            assert check(absent_reader.get(root(lane)+"/mailboxes")) == check(reader.get(root(lane)+"/mailboxes"))
            check(absent_cross.get(item_path), 403)
            check(absent_cross.get(item_path.replace(str(tenants[lane]), str(tenants[1-lane]))), 404)
            # Dependent operations fail without mutating quota, display name or
            # pending state; test a partially prepared local update too.
            for reply in (
                absent.get(root(lane)+f"/domains/{domains[lane]}/routing-preview"),
                absent.get(root(lane)+f"/domains/{domains[lane]}/dns-preview"),
                absent.patch(item_path, json={"display_name":"Must not persist", "quota_bytes":5*QUOTA}),
            ):
                check(reply, 503)
                assert "no-store" in reply.headers["cache-control"]
            assert snapshot(restored) == stable
            review = check((absent if lane == 0 else operator).get(preview_path, params={"address": address}))
            assert review == dict(mailbox_id=box, tenant_id=str(tenants[lane]), address=address,
                                  status="active", revision=review["revision"], request_id=review["request_id"],
                                  sync="pending", dispatched=False)
            assert review["revision"] in (4, 5)
            payload = dict(mailbox_id=box, request_id=review["request_id"],
                           expected_revision=review["revision"], status="suspended")
            saved_path = root(lane)+"/mailboxes/"+box+"/desired-state/receipt/"+review["request_id"]
            expected = dict(payload, tenant_id=str(tenants[lane]), revision=review["revision"]+1,
                            sync="pending", dispatched=False)
            check(operator.get(saved_path), 404)
            check(reader.get(preview_path, params={"address": address}), 403)
            check(reader.post(path, json=payload), 403)
            check(cross.post(path, json=payload), 403)
            check(cross.get(saved_path.replace(str(tenants[lane]), str(tenants[1-lane]))), 404)
            check(cross.post(path.replace(str(tenants[lane]), str(tenants[1-lane])), json=payload), 404)
            with failed_audit(restored):
                failed = operator.post(path, json=payload)
                check(failed, 503)
                assert "no-store" in failed.headers["cache-control"]
                check(operator.get(saved_path), 404)
                assert snapshot(restored) == stable
            if lane == 0:
                unknown = absent.post(path, json=payload, headers={"X-Synthetic-Lost": "1"})
                check(unknown, 503)
                assert "no-store" in unknown.headers["cache-control"]
            else:
                barrier = Barrier(2)
                def submit(_):
                    with Client(base_url=race_origin, trust_env=False, timeout=10,
                                headers=headers(new_tokens[str(tenants[lane]), str(writers[lane])])) as contender:
                        barrier.wait(timeout=10)
                        return check(contender.post(path, json=payload))
                with ThreadPoolExecutor(max_workers=2) as pool:
                    assert list(pool.map(submit, (1, 2))) == [expected, expected]
            changed = snapshot(restored)
            assert check(operator.get(saved_path)) == expected
            assert check(absent.get(saved_path)) == expected
            assert check(absent.post(path, json=payload)) == expected
            assert snapshot(restored) == changed
            assert reconcile(stable, changed, mailbox_id=box, tenant_id=str(tenants[lane]),
                actor_id=str(writers[lane]), action=f"mailbox.desired-state.v1.suspended.{review['revision']}",
                changes={"status": "suspended"}, request_id=review["request_id"]) == expected["revision"]
            assert check(reader.get(root(lane)+"/mailboxes/"+box))["status"] == "suspended"
            check(reader.get(saved_path), 403)
            check(operator.post(path, json=dict(payload, status="active")), 409)
            check(operator.post(path, json=dict(payload, request_id=str(uuid4()))), 409)
            assert snapshot(restored) == changed
            restore_preview = check(operator.get(preview_path, params={"address": address}))
            assert restore_preview["status"] == "suspended" and restore_preview["revision"] == expected["revision"]
            restore_payload = dict(mailbox_id=box, request_id=restore_preview["request_id"],
                                   expected_revision=expected["revision"], status="active")
            for reply in (absent.post(path, json=restore_payload), absent.post(item_path+"/restore")):
                check(reply, 503)
                assert "no-store" in reply.headers["cache-control"]
            assert check(absent.get(saved_path)) == expected
            assert snapshot(restored) == changed
            unavailable.add(tenants[lane])
            check(operator.post(path, json=restore_payload), 404)
            # Historical receipt does not require the current domain adapter.
            assert check(operator.get(saved_path)) == expected
            assert snapshot(restored) == changed
            unavailable.remove(tenants[lane])
            adapter_errors.add(tenants[lane])
            unavailable_reply = operator.post(path, json=restore_payload)
            check(unavailable_reply, 503)
            assert "no-store" in unavailable_reply.headers["cache-control"]
            assert check(operator.get(saved_path)) == expected
            assert snapshot(restored) == changed
            adapter_errors.remove(tenants[lane])
            restored_receipt = check(operator.post(path, json=restore_payload))
            assert restored_receipt == dict(restore_payload, tenant_id=str(tenants[lane]),
                                            revision=expected["revision"]+1, sync="pending", dispatched=False)
            final_review = snapshot(restored)
            assert reconcile(changed, final_review, mailbox_id=box, tenant_id=str(tenants[lane]),
                actor_id=str(writers[lane]), action=f"mailbox.desired-state.v1.active.{expected['revision']}",
                changes={"status": "active"}, request_id=restore_payload["request_id"]) == restored_receipt["revision"]
            assert check(operator.get(saved_path)) == expected
            assert check(operator.post(path, json=payload)) == expected  # historical replay, not a second suspension
            assert check(absent.get(item_path+"/desired-state/receipt/"+restore_payload["request_id"])) == restored_receipt
            assert check(absent.get(saved_path)) == expected
            assert snapshot(restored) == final_review and snapshot(source) == before
            with Client(base_url=race_origin, trust_env=False, timeout=10) as anonymous:
                check(anonymous.get(saved_path), 401)
                check(anonymous.post(path, json=payload), 401)
            with _loopback(app(service_db, recovered, expired=True)) as expired_origin:
                expired_operator = client(expired_origin, lane, writers[lane], new_tokens)
                check(expired_operator.get(saved_path), 403)
                check(expired_operator.post(path, json=payload), 403)
                check(expired_operator.get(preview_path, params={"address": address}), 403)
            assert snapshot(restored) == final_review
        assert len(reviewed_lost) == 1
        print(f"Mail Operations explicit absent domain/package/queue/signing adapters: local suspension, historical receipts and recovered activation reconciled; Security={secured}; no transport", flush=True)
        print(f"Reviewed mailbox transitions: Security={secured}; tenants=2; rollback=2; concurrent exact replay=2; lost reply=1; historical receipt=2; no transport", flush=True)
        if browser:
            from .mailbox_review_browser import exercise_browser
            with _loopback(app(service_db, recovered, lose=True, web=True)) as browser_origin:
                exercise_browser(browser_origin, root(0), tenants[0], writers[0],
                    secrets[str(tenants[0]), str(writers[0])], recovered, restored, fixture_rows[0]["address"])
            assert len(reviewed_lost) == 2
        for token in new_tokens.values():
            recovered.logout(token)
            assert recovered.resolve(token) is None
        final = snapshot(restored)
        assert not final["product_login", "sessions"] and not final["product_login", "flows"]
        assert final["product_login", "accounts"] == before["product_login", "accounts"]
        if secured:
            assert not final["product_login", "security_devices"]
        assert snapshot(source) == before
        print(f"Composite mailbox pending state, restricted service and fresh restored login passed: Security={secured}; tenants=2; exact lost replies=2; no transport, no live actions", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--review-browser", action="store_true")
    args = parser.parse_args()
    if args.review_browser:
        exercise(False, browser=True)
    else:
        for mode in (False, True):
            exercise(mode)
