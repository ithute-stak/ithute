"""Rehearse one reviewed rejection using disposable databases and synthetic identities."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from threading import Barrier
from types import SimpleNamespace
from uuid import uuid4


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from fastapi import HTTPException
    from sqlalchemy import select, text
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.orm import Session
    from ithute_customer_operations import storage as m
    from ithute_customer_operations.service import application
    from ithute_shared.login import initialize, lifecycle
    from ithute_shared.login.organisations import initialize as registry, organisations
    from ithute_shared.login.storage import accounts, sessions
    from ithute_shared.security import storage as security
    from . import rejected_application_seed as seed, application_seed as pending
    from . import organisation_seed as directory, customer_profile_seed as profiles
    from .test_customer_profile_seed import reject
    from .rehearse import disposable, snapshot

    product = "customer_operations"
    tenant, applicant, reviewer, operator, other = [uuid4() for _ in range(5)]
    start = datetime(2026, 1, 2, tzinfo=timezone.utc)
    decision = start + timedelta(days=1)
    request = pending.PendingV1(
        tenant, applicant, uuid4(), uuid4(), "Test Company", "test", start
    )
    scope = seed.RejectionV1(
        request,
        uuid4(),
        uuid4(),
        reviewer,
        decision,
        decision + timedelta(seconds=1),
        "Synthetic missing details",
        decision + timedelta(days=1),
    )
    assert scope.reason not in repr(scope) and request.company not in repr(scope)
    with disposable() as (fresh, pg):
        source, target, restored, wrong = [
            fresh("reject_" + name)
            for name in ("source", "target", "restored", "wrong")
        ]
        with source.begin() as db:
            db.execute(text("""
            CREATE TABLE tenants(id uuid PRIMARY KEY,name text,status text,created_at timestamptz,
                requested_plan_code text,requires_approval boolean,approved_at timestamptz,
                approved_by_user_id uuid,rejected_at timestamptz,rejection_reason text);
            CREATE TABLE users(id uuid PRIMARY KEY,is_active boolean,is_platform_owner boolean,created_at timestamptz);
            CREATE TABLE tenant_memberships(id uuid PRIMARY KEY,tenant_id uuid REFERENCES tenants,
                user_id uuid REFERENCES users,role text,status text,created_at timestamptz,UNIQUE(tenant_id,user_id));
            CREATE TABLE customer_profiles(id uuid PRIMARY KEY,tenant_id uuid UNIQUE REFERENCES tenants,
                billing_email text,phone text,address_line1 text,address_line2 text,city text,country text,
                company_registration_number text,tax_number text,created_at timestamptz,updated_at timestamptz);
            CREATE TABLE audit_logs(id uuid PRIMARY KEY,tenant_id uuid,actor_user_id uuid,
                action text,resource_type text,resource_id text,created_at timestamptz,metadata_json text);
            CREATE TABLE tenant_subscriptions(id uuid PRIMARY KEY,tenant_id uuid REFERENCES tenants);
            """))
            params = {**vars(request), **vars(scope)}
            db.execute(
                text(
                    """INSERT INTO tenants VALUES(:tenant,:company,'active',:created,:plan,true,NULL,NULL,:rejected_at,:reason)"""
                ),
                params,
            )
            db.execute(
                text(
                    "INSERT INTO users VALUES(:applicant,true,false,:created),(:reviewer,true,true,:created)"
                ),
                params,
            )
            db.execute(
                text(
                    "INSERT INTO tenant_memberships VALUES(:membership,:tenant,:applicant,'tenant_admin','active',:created)"
                ),
                params,
            )
            db.execute(
                text(
                    "INSERT INTO customer_profiles(id,tenant_id,country,created_at,updated_at) VALUES(:profile,:tenant,'Lesotho',:created,:created)"
                ),
                params,
            )
            for row in scope.history().values():
                metadata = (
                    json.dumps({"reason": scope.reason})
                    if row["action"] == seed.REJECT
                    else None
                )
                db.execute(
                    text("""INSERT INTO audit_logs VALUES(:id,:tenant_id,:actor_user_id,
                    :action,:resource_type,:resource_id,:created_at,:metadata)"""),
                    dict(row, metadata=metadata),
                )
        reject(lambda: pending.snapshot(source, request))
        original = snapshot(source)
        org = directory.snapshot(source, product, [tenant])
        assert org.rows[0].state == "rejected"
        approved = [(tenant, request.profile)]
        profile = profiles.snapshot(source, approved)
        initialize(wrong, "billing")
        initialize(target, product)
        registry(target, product)
        m.initialize(target)
        audit = m.AuditLog.__table__
        table = m.Application.__table__

        def stage(db, evidence=scope, *, apply=True, actor=operator):
            return seed.stage(db, source, evidence, apply=apply, operator=actor)

        def refuse(db, evidence=scope):
            for apply in (False, True):
                reject(lambda: stage(db, evidence, apply=apply))

        with wrong.begin() as db:
            refuse(db)
        with target.begin() as db:
            directory.stage(db, org, apply=True)
            db.execute(m.Account.__table__.insert().values(tenant_id=tenant))
            profiles.stage(db, profile, approved, apply=True, operator=operator)
            for name, subject in (("applicant", applicant), ("reviewer", reviewer)):
                refuse(db)
                db.execute(
                    accounts.insert().values(
                        id=str(uuid4()),
                        tenant=str(tenant),
                        subject=str(subject),
                        username=name,
                        active=False,
                        permissions=[],
                    )
                )
            assert stage(db, apply=False) == dict(source=3, matched=0, inserted=0)
            for actor in (None, applicant, reviewer):
                reject(lambda: stage(db, actor=actor))
            for changes in (
                dict(decision=scope.submission),
                dict(reviewer=applicant),
                dict(request=replace(request, profile=uuid4())),
                dict(event_at=start),
                dict(reason="Other reason"),
                dict(cutoff=decision),
                dict(submission=uuid4()),
            ):
                refuse(db, replace(scope, **changes))
            reject(lambda: stage(db, apply=1))
            reject(lambda: seed.stage(db, target, scope))
        with target.connect() as db:
            refuse(db)
        with target.execution_options(isolation_level="AUTOCOMMIT").begin() as db:
            refuse(db)
        with target.execution_options(isolation_level="REPEATABLE READ").begin() as db:
            assert not db.scalar(select(organisations.c.active))
            with target.begin() as other_db:
                other_db.execute(organisations.update().values(active=True))
            refuse(db)
        with target.begin() as db:
            refuse(db)
            db.execute(organisations.update().values(active=False))
            reject(
                lambda: seed.stage(
                    db, source.execution_options(isolation_level="AUTOCOMMIT"), scope
                )
            )
        lifecycle.initialize(target, product)
        security.initialize(target, product)
        with target.begin() as db:
            key = db.scalar(
                select(accounts.c.id).where(accounts.c.subject == str(reviewer))
            )
            assert stage(db, apply=False) == dict(source=3, matched=0, inserted=0)
        before = snapshot(target)
        # Mutations here and below exist only in the isolated fixture.
        for change, undo in (
            (
                "UPDATE audit_logs SET action='customer.application.approve' WHERE id=:decision",
                "UPDATE audit_logs SET action='customer.application.reject' WHERE id=:decision",
            ),
            (
                "UPDATE audit_logs SET resource_id='different' WHERE id=:decision",
                "UPDATE audit_logs SET resource_id=CAST(:tenant AS text) WHERE id=:decision",
            ),
            (
                "UPDATE tenants SET rejection_reason='Reason changed'",
                "UPDATE tenants SET rejection_reason=:reason",
            ),
            (
                "UPDATE tenant_memberships SET status='suspended'",
                "UPDATE tenant_memberships SET status='active'",
            ),
            (
                "UPDATE users SET is_active=false WHERE id=:applicant",
                "UPDATE users SET is_active=true WHERE id=:applicant",
            ),
            (
                "WITH parent AS (INSERT INTO users VALUES(:other,true,false,:created) RETURNING id) INSERT INTO tenant_memberships SELECT id,:tenant,id,'tenant_admin','active',:created FROM parent",
                "WITH child AS (DELETE FROM tenant_memberships WHERE id=:other RETURNING user_id) DELETE FROM users WHERE id IN (SELECT user_id FROM child)",
            ),
            (
                "UPDATE users SET is_platform_owner=false WHERE id=:reviewer",
                "UPDATE users SET is_platform_owner=true WHERE id=:reviewer",
            ),
            (
                "UPDATE tenants SET approved_at=created_at",
                "UPDATE tenants SET approved_at=NULL",
            ),
            (
                "UPDATE audit_logs SET metadata_json='{}' WHERE id=:decision",
                "UPDATE audit_logs SET metadata_json=:meta WHERE id=:decision",
            ),
            (
                "UPDATE audit_logs SET tenant_id=:other WHERE id=:decision",
                "UPDATE audit_logs SET tenant_id=:tenant WHERE id=:decision",
            ),
            (
                "UPDATE audit_logs SET actor_user_id=:applicant WHERE id=:decision",
                "UPDATE audit_logs SET actor_user_id=:reviewer WHERE id=:decision",
            ),
            (
                "INSERT INTO audit_logs SELECT :other,tenant_id,actor_user_id,action,resource_type,resource_id,created_at,metadata_json FROM audit_logs WHERE id=:decision",
                "DELETE FROM audit_logs WHERE id=:other",
            ),
            (
                "INSERT INTO tenant_subscriptions VALUES(:other,:tenant)",
                "DELETE FROM tenant_subscriptions WHERE id=:other",
            ),
            (
                "INSERT INTO tenant_memberships VALUES(:other,:tenant,:reviewer,'member','active',:created)",
                "DELETE FROM tenant_memberships WHERE id=:other",
            ),
            (
                "ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY",
                "ALTER TABLE audit_logs DISABLE ROW LEVEL SECURITY",
            ),
        ):
            args = dict(params, other=other, meta=json.dumps({"reason": scope.reason}))
            with source.begin() as db:
                db.execute(text(change), args)
            with target.begin() as db:
                refuse(db)
            with source.begin() as db:
                db.execute(text(undo), args)
        assert snapshot(source) == original
        for change in (
            accounts.update()
            .values(issuer="synthetic", external_id="linked")
            .where(accounts.c.id == key),
            lifecycle.tickets.insert().values(
                digest="fixture",
                tenant=str(tenant),
                account=key,
                subject=str(other),
                purpose="recover",
                name="old-name",
                expires=1,
            ),
            sessions.insert().values(fingerprint="fixture", account=key, expires=1),
            security.members.insert().values(
                account=key,
                role="reviewer",
                permissions=["customer_operations.manage"],
                version=1,
            ),
            security.requests.insert().values(
                id=str(uuid4()),
                tenant=str(tenant),
                target=str(reviewer),
                requester=str(other),
                role="reviewer",
                permissions=[],
                version=1,
                expires=1,
                status="pending",
            ),
            security.devices.insert().values(
                id=str(uuid4()),
                fingerprint="fixture",
                account=key,
                issued=1,
                device="test",
                method="local",
                verified=1,
            ),
            security.factors.insert().values(
                account=key, reference="test", last_step=1, failures=0, retry=0
            ),
            text(
                "ALTER TABLE product_login.security_members ENABLE ROW LEVEL SECURITY"
            ),
            accounts.update().values(active=True),
            accounts.update().values(permissions=["support.manage"]),
            organisations.update().values(active=True),
            audit.delete().where(audit.c.action == "profile.seed.v1"),
            audit.insert().values(**scope.history()[scope.decision]),
            audit.insert().values(
                tenant_id=tenant,
                actor_user_id=operator,
                action="seed.application.pending.v1",
                resource_type="application",
                resource_id=str(tenant),
            ),
            text("ALTER TABLE customer_operations.audit ENABLE ROW LEVEL SECURITY"),
        ):
            with target.begin() as db:
                db.execute(change)
                refuse(db)
                db.rollback()
        with target.begin() as db:
            db.execute(
                text(
                    "ALTER TABLE customer_operations.audit ADD CONSTRAINT fail_import CHECK(action<>'seed.application.rejected.v1')"
                )
            )
            try:
                stage(db)
            except IntegrityError:
                pass
            else:
                raise AssertionError("Expected failed import audit")
            assert not db.execute(select(table)).all()
            assert db.scalars(select(audit.c.action)).all() == ["profile.seed.v1"]
            db.rollback()
        with target.begin() as db:
            assert stage(db)["inserted"] == 3
            db.rollback()
        assert snapshot(target) == before
        gate = Barrier(2)

        def race(_):
            with target.begin() as db:
                gate.wait(timeout=15)
                return stage(db)["inserted"]

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(race, range(2))) == [0, 3]
        pg("pg_dump", "-Fc", "-f", "rejected.dump", "reject_target")
        pg("pg_restore", "-1", "-e", "-d", "reject_restored", "rejected.dump")
        assert snapshot(target) == snapshot(restored)
        for engine in (target, restored):
            with engine.begin() as db:
                reject(lambda: stage(db, actor=uuid4()))
                assert stage(db) == dict(source=3, matched=3, inserted=0)
                assert len(db.execute(select(audit)).all()) == 4
                assert not db.execute(select(m.TrialRequest)).all()
                assert not db.execute(select(m.Notification)).all()
                assert (
                    db.execute(select(accounts.c.active, accounts.c.permissions)).all()
                    == [(False, [])] * 2
                )
                for change in (
                    audit.delete().where(audit.c.id == scope.decision),
                    audit.delete().where(audit.c.action == seed.IMPORT),
                    table.update().values(reviewer=other),
                    table.update().values(status="pending"),
                    m.TrialRequest.__table__.insert().values(
                        tenant_id=tenant, plan_code=request.plan, period_days=14
                    ),
                ):
                    with db.begin_nested() as savepoint:
                        db.execute(change)
                        refuse(db)
                        savepoint.rollback()
            with Session(engine) as db:
                actor = SimpleNamespace(id=applicant, is_platform_owner=False)
                row = application((db, tenant, actor))
                assert (row.status, row.reviewer, row.reason, row.decided_at) == (
                    "rejected",
                    reviewer,
                    scope.reason,
                    scope.rejected_at,
                )
                for org_id, subject in ((other, applicant), (tenant, other)):
                    try:
                        application(
                            (
                                db,
                                org_id,
                                SimpleNamespace(id=subject, is_platform_owner=False),
                            )
                        )
                    except HTTPException as exc:
                        assert exc.status_code == 404
                    else:
                        raise AssertionError("Unexpected application access")
        assert snapshot(target) == snapshot(restored) and snapshot(source) == original
        for engine in (source, target, restored, wrong):
            engine.dispose()
    print(
        "Rejected application v1 preserved both audit IDs, denied ambiguous ownership and passed rollback, race and restore"
    )


if __name__ == "__main__":
    run()
