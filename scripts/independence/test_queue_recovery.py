"""Offline approved and rejected reviews across two disposable snapshots."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from threading import Barrier
from time import time
from uuid import uuid4


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from fastapi.testclient import TestClient
    from sqlalchemy import func, select, text
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.orm import sessionmaker
    from ithute_shared import ProductSession
    from ithute_mail_operations import create_app
    from ithute_mail_operations.recovery import DecisionV1, reconcile
    from ithute_mail_operations.service import Operations, QueueSnapshot
    from ithute_mail_operations.storage import Account, Audit, QueueReview, initialize
    from .rehearse import disposable, snapshot

    tenant, other, requester, reviewer, key = (uuid4() for _ in range(5))
    path = f"/api/v1/mail_operations/tenants/{tenant}/queue/reviews"
    pairs = (("AB123", "retry", "approved"), ("CD456", "delete", "rejected"))

    async def verify(token):
        actor = requester if token == "request" else reviewer
        permissions = {"mail.queue.read", "mail.queue.review"}
        if token == "review":
            permissions.add("mail.queue.approve")
        return ProductSession(
            "mail_operations", str(actor), str(tenant),
            frozenset(permissions), int(time()) + 180,
        )

    def unused(*_):
        raise AssertionError("Unexpected provider")

    def client(engine, offline=False):
        def queue(org):
            if offline:
                raise TimeoutError("Offline snapshot")
            assert org == tenant
            return QueueSnapshot(tenant, key, ("AB123", "CD456"))

        service = Operations(
            sessionmaker(engine), unused, unused, unused, "unused.invalid",
            "unused.invalid", queue=queue,
        )
        return TestClient(create_app(service=service, verify=verify))

    def payload(code, action):
        return dict(snapshot_id=str(key), queue_id=code, action=action)

    def post(http, code, action, decision, token="review"):
        return http.post(
            path + "/decision",
            headers={"Authorization": "Bearer " + token},
            json=dict(payload(code, action), decision=decision),
        )

    with disposable() as (fresh, execute):
        newer, older = fresh("review_source"), fresh("review_restore")
        try:
            initialize(newer)
            with newer.begin() as db:
                db.execute(Account.__table__.insert(), [
                    {"tenant_id": tenant}, {"tenant_id": other},
                ])
            # Begin the reviewer transaction before a separate writer submits
            # its request. READ COMMITTED can see that request after the lock
            # wait, even though transaction_timestamp() still predates it.
            with newer.connect() as waiting, client(newer) as http:
                started = waiting.scalar(select(func.now()))
                for code, action, _ in pairs:
                    r = http.post(
                        path + "/request", headers={"Authorization": "Bearer request"},
                        json=payload(code, action),
                    )
                    assert r.status_code == 200 and r.json()["status"] == "pending"
                before = snapshot(newer)
                with client(waiting) as delayed:
                    assert post(delayed, *pairs[0]).status_code == 200
                    created = waiting.scalar(
                        select(QueueReview.created_at).filter_by(queue_id="AB123")
                    )
                    decided = waiting.scalar(
                        select(Audit.created_at).filter_by(action="queue.approved")
                    )
                    assert started < created <= decided
                    assert post(delayed, *pairs[0]).status_code == 200
                waiting.rollback()
                assert snapshot(newer) == before
                execute("pg_dump", "-Fc", "-f", "review.dump", "review_source")
                execute("pg_restore", "-e", "-1", "-d", "review_restore", "review.dump")
                assert snapshot(older) == before
                for code, action, decision in pairs:
                    assert post(http, code, action, decision, "request").status_code == 403
                    assert post(http, code, action, decision).json() == dict(
                        status=decision, dispatched=False,
                    )
            after = snapshot(newer)

            # A consistent request/audit pair can still be too late to approve.
            # Exercise a damaged restore without altering the baseline backup.
            damaged = fresh("review_clock")
            try:
                execute("pg_restore", "-e", "-1", "-d", "review_clock", "review.dump")
                with sessionmaker(damaged).begin() as db:
                    request = db.get(QueueReview, (tenant, key, "AB123"))
                    audit = db.scalars(select(Audit).filter_by(resource="AB123")).one()
                    request.created_at += timedelta(days=1)
                    audit.created_at = request.created_at
                changed = snapshot(damaged)
                with client(damaged) as http:
                    headers = {"Authorization": "Bearer review"}
                    assert post(http, *pairs[0]).status_code == 409
                    assert http.get(path, headers=headers).status_code == 409
                    url = f"{path}/{key}/AB123/retry"
                    assert http.get(url + "/status", headers=headers).status_code == 409
                    assert http.get(
                        url + "/receipt", headers={"Authorization": "Bearer request"}
                    ).status_code == 409
                    valid = f"{path}/{key}/CD456/delete/status"
                    assert http.get(valid, headers=headers).json()["status"] == "pending"
                assert snapshot(damaged) == changed
                with sessionmaker(damaged).begin() as db:
                    request = db.get(QueueReview, (tenant, key, "AB123"))
                    db.add(Audit(
                        tenant_id=tenant, actor=reviewer, resource=f"{key}/CD456/delete",
                        action="queue.rejected", created_at=request.created_at,
                    ))
                changed = snapshot(damaged)
                with client(damaged, offline=True) as http:
                    assert http.get(valid, headers=headers).status_code == 409
                    assert post(http, *pairs[1]).status_code == 409
                assert snapshot(damaged) == changed
            finally:
                damaged.dispose()

            # Pin synthetic event IDs and times to the expected actors and outcomes.
            items = []
            with sessionmaker(newer)() as db:
                for code, action, decision in pairs:
                    review = db.get(QueueReview, (tenant, key, code))
                    event = db.scalars(select(Audit).where(Audit.resource == code)).one()
                    result = db.scalars(select(Audit).where(
                        Audit.resource == f"{key}/{code}/{action}"
                    )).one()
                    items.append(DecisionV1(
                        tenant, key, code, action, requester, review.created_at,
                        event.id, reviewer, decision, result.created_at, result.id,
                    ))
            approved = tuple(items)
            first, last = approved

            def reject(db, evidence, scope=tenant):
                try:
                    reconcile(newer, db, scope, evidence)
                except ValueError:
                    return
                raise AssertionError("Unverified evidence accepted")

            with older.connect() as db, db.begin() as transaction:
                reject(db, approved, other)
                reject(db, ())
                reject(db, (first, first))
                for changes in (
                    dict(tenant=other), dict(requester=reviewer),
                    dict(reviewer=uuid4()), dict(snapshot=uuid4()),
                    dict(action="retry"), dict(decision="approved"),
                    dict(queue_id="cd456"), dict(request_audit=uuid4()),
                    dict(decision_audit=first.decision_audit),
                    dict(decided_at=last.decided_at.replace(tzinfo=None)),
                ):
                    reject(db, (first, replace(last, **changes)))
                assert reconcile(newer, db, tenant, approved) == 2
                assert reconcile(newer, db, tenant, approved) == 0
                transaction.rollback()
            assert snapshot(older) == before

            # Matching both sides to the same store proves nothing, even on replay.
            with newer.begin() as db:
                reject(db, approved)
            with older.execution_options(isolation_level="AUTOCOMMIT").begin() as db:
                reject(db, approved)
            with older.begin() as db:
                try:
                    reconcile(newer.execution_options(isolation_level="AUTOCOMMIT"), db, tenant, approved)
                except ValueError as exc:
                    assert str(exc) == "Separate frozen review source required"
                else:
                    raise AssertionError("Source without stable snapshot accepted")
            for relation in ("accounts", "queue_reviews", "audit"):
                # An owner may bypass RLS. Accept neither a filtered result nor
                # a test that passed only because the rehearsal runs as owner.
                with older.connect() as db, db.begin() as transaction:
                    db.execute(text(f"ALTER TABLE mail_operations.{relation} ENABLE ROW LEVEL SECURITY"))
                    reject(db, approved)
                    transaction.rollback()
                with newer.begin() as db:
                    db.execute(text(f"ALTER TABLE mail_operations.{relation} ENABLE ROW LEVEL SECURITY"))
                with older.begin() as db:
                    reject(db, approved)
                with newer.begin() as db:
                    db.execute(text(f"ALTER TABLE mail_operations.{relation} DISABLE ROW LEVEL SECURITY"))
            for change in (
                "ALTER TABLE mail_operations.audit DROP CONSTRAINT audit_pkey",
                "ALTER TABLE mail_operations.queue_reviews DROP CONSTRAINT queue_reviews_tenant_id_fkey",
                "CREATE TABLE mail_operations.extra_audit () INHERITS (mail_operations.audit)",
            ):
                with older.connect() as db, db.begin() as transaction:
                    db.execute(text(change))
                    reject(db, approved)
                    transaction.rollback()
            assert snapshot(older) == before

            # Legacy request events omit the snapshot. Never use one event
            # for two requests at the same instant in either database.
            def duplicate(db, **changes):
                row = dict(
                    tenant_id=tenant, snapshot_id=uuid4(), queue_id=first.queue_id,
                    actor=first.requester, action=first.action, created_at=first.requested_at,
                )
                db.execute(QueueReview.__table__.insert().values({**row, **changes}))

            with older.begin() as db:
                duplicate(db)
                reject(db, approved)
                assert db.scalar(select(Audit.id).where(Audit.id == first.decision_audit)) is None
                db.rollback()
            with older.begin() as db:
                duplicate(db, tenant_id=other)
                duplicate(db, created_at=first.requested_at + timedelta(seconds=1))
                assert reconcile(newer, db, tenant, approved) == 2
                db.rollback()
            # Use an extra disposable copy to keep the reviewed source frozen.
            ambiguous = fresh("review_ambiguous")
            try:
                execute("pg_dump", "-Fc", "-f", "ambiguous.dump", "review_source")
                execute("pg_restore", "-e", "-1", "-d", "review_ambiguous", "ambiguous.dump")
                with ambiguous.begin() as db:
                    duplicate(db)
                with older.begin() as db:
                    try:
                        reconcile(ambiguous, db, tenant, approved)
                    except ValueError:
                        pass
                    else:
                        raise AssertionError("Ambiguous source request accepted")
            finally:
                ambiguous.dispose()
            assert snapshot(older) == before

            # Fail the second insert. Even a caller that catches the exception
            # must not commit the first event.
            with older.connect() as db, db.begin() as transaction:
                db.execute(Audit.__table__.insert(), dict(last.event(), tenant_id=other))
                try:
                    reconcile(newer, db, tenant, approved)
                except IntegrityError:
                    pass
                else:
                    raise AssertionError("Audit identity collision accepted")
                assert db.scalar(select(Audit.id).where(Audit.id == first.decision_audit)) is None
                transaction.rollback()
            with older.connect() as db, db.begin() as transaction:
                db.execute(Audit.__table__.insert(), dict(last.event(), action="queue.approved"))
                reject(db, approved)
                transaction.rollback()
            assert snapshot(older) == before

            barrier = Barrier(2)

            def restore(_):
                with older.begin() as db:
                    barrier.wait(timeout=10)
                    return reconcile(newer, db, tenant, approved)

            with ThreadPoolExecutor(2) as pool:
                assert sorted(pool.map(restore, range(2))) == [0, 2]
            assert snapshot(older) == snapshot(newer) == after
            with client(older, offline=True) as http:
                for code, action, decision in pairs:
                    reply = http.get(
                        f"{path}/{key}/{code}/{action}/status",
                        headers={"Authorization": "Bearer review"},
                    )
                    assert reply.status_code == 200
                    assert reply.json() == dict(
                        payload(code, action), tenant_id=str(tenant),
                        status=decision, dispatched=False,
                    )
                    own = http.get(
                        f"{path}/{key}/{code}/{action}/receipt",
                        headers={"Authorization": "Bearer request"},
                    )
                    assert own.status_code == 200 and own.json() == reply.json()
                    assert snapshot(older) == after
                    assert post(http, code, action, decision).json() == dict(
                        status=decision, dispatched=False,
                    )
                    opposite = "approved" if decision == "rejected" else "rejected"
                    assert post(http, code, action, opposite).status_code == 409
            with client(older) as http:
                assert http.get(path, headers={"Authorization": "Bearer review"}).json() == []
            assert snapshot(older) == after
            # Keep a separate tenant history with a pending request that reuses
            # the first queue ID in a later snapshot. No transport is available.
            from ithute_mail_operations.recovery import (
                PendingV2,
                QueueHistoryV2,
                reconcile_history,
            )
            from .test_customer_profile_seed import reject as refuse

            history_source, history_target = fresh("history_new"), fresh("history_old")
            execute("pg_dump", "-Fc", "-f", "new.dump", "review_source")
            execute("pg_restore", "-e", "-1", "-d", "history_new", "new.dump")
            execute("pg_restore", "-e", "-1", "-d", "history_old", "review.dump")
            with history_source.connect() as db:
                at = db.scalar(select(func.clock_timestamp()))
            assert at > max(item.decided_at for item in approved)
            pending = PendingV2(
                tenant, uuid4(), first.queue_id, "delete", requester, at, uuid4()
            )
            history = QueueHistoryV2(tenant, at, approved, (pending,))
            reviews, audits = QueueReview.__table__, Audit.__table__
            extra_request = dict(
                tenant_id=tenant,
                snapshot_id=pending.snapshot,
                queue_id=pending.queue_id,
                actor=requester,
                action=pending.action,
                created_at=at,
            )
            extra_event = dict(
                tenant_id=tenant,
                resource=pending.queue_id,
                actor=requester,
                action="queue.review.delete",
                created_at=at,
                id=pending.request_audit,
            )
            for engine in (history_source, history_target):
                with engine.begin() as db:
                    db.execute(reviews.insert().values(**extra_request))
                    db.execute(audits.insert().values(**extra_event))
            unchanged = snapshot(history_target)

            def complete(db, review=history, apply=True):
                return reconcile_history(history_source, db, review, apply=apply)

            with history_target.begin() as db:
                for change in (
                    dict(tenant=other),
                    dict(captured=at.replace(tzinfo=None)),
                    dict(captured=at - timedelta(seconds=1)),
                    dict(decisions=(first,)),
                    dict(pending=()),
                    dict(pending=(replace(pending, snapshot=first.snapshot),)),
                    dict(pending=(replace(pending, tenant=other),)),
                    dict(pending=(replace(pending, requester=reviewer),)),
                    dict(pending=(replace(pending, requested_at=first.requested_at),)),
                    dict(
                        pending=(replace(pending, request_audit=first.decision_audit),)
                    ),
                    dict(pending=(replace(pending, queue_id="ab123"),)),
                ):
                    refuse(lambda: complete(db, replace(history, **change)))
                assert reconcile_history(history_source, db, history) == dict(
                    decisions=2, pending=1, missing=2, inserted=0
                )
                assert complete(db)["inserted"] == 2
                assert complete(db)["missing"] == 0
                db.rollback()
            assert snapshot(history_target) == unchanged
            with history_target.execution_options(
                isolation_level="REPEATABLE READ"
            ).begin() as db:
                refuse(lambda: complete(db))
            with history_source.begin() as db:
                refuse(lambda: complete(db))
            # One orphan receipt in either database must block the whole recovery.
            orphan = dict(
                last.event(),
                id=uuid4(),
                resource=f"{pending.snapshot}/{pending.queue_id}/delete",
                created_at=at,
            )
            with history_source.begin() as db:
                db.execute(audits.insert().values(**orphan))
            with history_target.begin() as db:
                refuse(lambda: complete(db))
            with history_source.begin() as db:
                db.execute(audits.delete().where(audits.c.id == orphan["id"]))
            with history_target.begin() as db:
                for mutation in (
                    audits.insert().values(**orphan),
                    audits.insert().values(**dict(orphan, action="unknown")),
                    audits.delete().where(audits.c.id == pending.request_audit),
                    audits.insert().values(**dict(extra_event, id=uuid4())),
                    reviews.delete().where(reviews.c.snapshot_id == pending.snapshot),
                    reviews.insert().values(**dict(extra_request, snapshot_id=uuid4())),
                ):
                    with db.begin_nested() as simulated:
                        db.execute(mutation)
                        refuse(lambda: complete(db, apply=False))
                        refuse(lambda: complete(db))
                        simulated.rollback()
                db.execute(
                    audits.insert().values(**dict(last.event(), tenant_id=other))
                )
                try:
                    complete(db)
                except IntegrityError:
                    pass
                else:
                    raise AssertionError("Cross-tenant audit ID reused")
                assert (
                    db.scalar(select(Audit.id).where(Audit.id == first.decision_audit))
                    is None
                )
                db.rollback()
            assert snapshot(history_target) == unchanged
            with history_target.begin() as db:
                db.execute(audits.insert().values(**dict(orphan, tenant_id=other)))
                db.execute(audits.insert().values(**first.event()))
                assert complete(db, apply=False)["missing"] == 1
                assert complete(db)["inserted"] == 1
                db.rollback()

            def restore_history(_):
                with history_target.begin() as db:
                    barrier.wait(timeout=10)
                    return complete(db)["inserted"]

            with ThreadPoolExecutor(2) as workers:
                assert sorted(workers.map(restore_history, range(2))) == [0, 2]
            assert snapshot(history_target) == snapshot(history_source)
            execute("pg_dump", "-Fc", "-f", "checked.dump", "history_old")
            copy = fresh("history_copy")
            execute("pg_restore", "-e", "-1", "-d", "history_copy", "checked.dump")
            with copy.begin() as db:
                assert complete(db) == dict(
                    decisions=2, pending=1, missing=0, inserted=0
                )
            with client(copy, offline=True) as http:
                result = http.get(
                    f"{path}/{pending.snapshot}/{pending.queue_id}/delete/status",
                    headers={"Authorization": "Bearer review"},
                )
                assert result.status_code == 200 and result.json() == dict(
                    tenant_id=str(tenant),
                    snapshot_id=str(pending.snapshot),
                    queue_id=pending.queue_id,
                    action="delete",
                    status="pending",
                    dispatched=False,
                )
                receipt = f"{path}/{pending.snapshot}/{pending.queue_id}/delete/receipt"
                auth = {"Authorization": "Bearer request"}
                assert http.get(receipt, headers=auth).json() == result.json()
                assert (
                    http.get(receipt.replace("delete", "retry"), headers=auth).status_code == 404
                )
                original = http.get(f"{path}/{key}/{pending.queue_id}/retry/receipt", headers=auth)
                assert original.status_code == 200 and original.json() == dict(
                    payload(pending.queue_id, "retry"),
                    tenant_id=str(tenant),
                    status="approved",
                    dispatched=False,
                )
                assert (
                    http.get(receipt, headers={"Authorization": "Bearer review"}).status_code
                    == 404
                )
            assert snapshot(copy) == snapshot(history_source)
            print("Requester receipts matched both decisions and the pending reused ID offline")
            for engine in (history_source, history_target, copy):
                engine.dispose()
            print(
                "Queue history v2 passed two decisions, one pending request, reused ID, rollback, race and offline restored replay"
            )
            print("Queue decisions v1 passed restore, conflict, rollback, race and offline replay")
        finally:
            newer.dispose()
            older.dispose()


if __name__ == "__main__":
    run()
