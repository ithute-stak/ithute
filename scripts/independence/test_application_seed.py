"""Explicit isolated rehearsal via python -m scripts.independence.test_application_seed."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4


def run():
    from .test_organisation_seed import check_product_pin

    if not __debug__:
        raise RuntimeError("Assertions required")
    from fastapi import HTTPException
    from sqlalchemy import select, text
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.orm import Session
    from ithute_customer_operations import storage as m
    from ithute_customer_operations.service import application
    from ithute_shared.login import initialize
    from ithute_shared.login.organisations import initialize as registry, organisations
    from ithute_shared.login.storage import accounts, sessions
    from ithute_shared.login import lifecycle
    from ithute_shared.security import storage as security
    from .application_seed import PendingV1, snapshot, stage
    from .test_customer_profile_seed import check_visibility, check_provenance, reject
    from .rehearse import disposable

    tenant, applicant, membership, profile, operator, other = [
        uuid4() for _ in range(6)
    ]
    product = "customer_operations"
    scope = PendingV1(
        tenant,
        applicant,
        membership,
        profile,
        "Synthetic",
        "test",
        datetime(2026, 12, 1, tzinfo=timezone.utc),
    )
    with disposable() as (fresh, pg):
        source, target, restored, wrong = [
            fresh("pending_" + name)
            for name in ("source", "target", "restore", "wrong")
        ]
        with source.begin() as db:
            db.execute(text("""CREATE TABLE public.tenants(
                id uuid PRIMARY KEY, name text, requested_plan_code text,
                created_at timestamptz, status text, requires_approval boolean,
                approved_at timestamptz, approved_by_user_id uuid,
                rejected_at timestamptz, rejection_reason text)"""))
            db.execute(text("""CREATE TABLE public.users(
                id uuid PRIMARY KEY, is_active boolean, created_at timestamptz)"""))
            db.execute(
                text("""INSERT INTO public.users VALUES
                (:applicant,true,:created),(:other,false,:created)"""),
                dict(**vars(scope), other=other),
            )
            db.execute(
                text(
                    """CREATE TABLE public.tenant_memberships(
                id uuid PRIMARY KEY, tenant_id uuid REFERENCES public.tenants,
                user_id uuid REFERENCES public.users, role text, status text, created_at timestamptz, UNIQUE(tenant_id,user_id))"""
                )
            )
            db.execute(
                text(
                    """CREATE TABLE public.customer_profiles(
                id uuid PRIMARY KEY, tenant_id uuid UNIQUE REFERENCES public.tenants)"""
                )
            )
            db.execute(
                text("""INSERT INTO public.tenants VALUES(
                :tenant,:company,:plan,:created,'active',true,NULL,NULL,NULL,NULL)"""),
                vars(scope),
            )
            db.execute(
                text(
                    """INSERT INTO public.customer_profiles VALUES(:profile,:tenant)"""
                ),
                vars(scope),
            )
            db.execute(
                text("""INSERT INTO public.tenant_memberships VALUES(
                :membership,:tenant,:applicant,'tenant_admin','active',:created)"""),
                vars(scope),
            )
        # A privileged reader can still see rows with RLS enabled. Refuse the
        # filtered schema even when these particular fixture rows are visible.
        with source.begin() as db:
            db.execute(
                text("ALTER TABLE public.tenant_memberships ENABLE ROW LEVEL SECURITY")
            )
        reject(lambda: snapshot(source, scope))
        with source.begin() as db:
            db.execute(
                text("ALTER TABLE public.tenant_memberships DISABLE ROW LEVEL SECURITY")
            )
            db.execute(
                text(
                    "ALTER TABLE public.tenant_memberships DROP CONSTRAINT tenant_memberships_tenant_id_user_id_key"
                )
            )
        reject(lambda: snapshot(source, scope))
        with source.begin() as db:
            db.execute(
                text(
                    "ALTER TABLE public.tenant_memberships ADD UNIQUE (tenant_id,user_id)"
                )
            )
        batch = snapshot(source, scope)
        assert batch == scope and scope.company not in repr(batch)
        for change in [
            dict(tenant=other),
            dict(applicant=other),
            dict(membership=other),
            dict(profile=other),
            dict(company="Other"),
            dict(plan="other"),
            dict(created=scope.created.replace(tzinfo=None)),
        ]:
            reject(lambda: snapshot(source, replace(scope, **change)))
        for sql, undo in [
            (
                "UPDATE public.users SET is_active=false",
                "UPDATE public.users SET is_active=true WHERE id=:applicant",
            ),
            (
                "UPDATE public.users SET created_at=created_at+interval '1 day'",
                "UPDATE public.users SET created_at=:created",
            ),
            (
                "UPDATE public.tenant_memberships SET created_at=created_at+interval '1 day'",
                "UPDATE public.tenant_memberships SET created_at=:created",
            ),
            (
                "UPDATE public.tenants SET approved_at=now()",
                "UPDATE public.tenants SET approved_at=NULL",
            ),
            (
                "UPDATE public.tenants SET rejected_at=now()",
                "UPDATE public.tenants SET rejected_at=NULL",
            ),
            (
                "UPDATE public.tenant_memberships SET status='suspended'",
                "UPDATE public.tenant_memberships SET status='active'",
            ),
            (
                "INSERT INTO public.tenant_memberships VALUES(:id,:tenant,:user,'tenant_admin','active',now())",
                "UPDATE public.tenant_memberships SET role='member' WHERE id=:id",
            ),
        ]:
            params = dict(
                id=uuid4(),
                tenant=tenant,
                user=other,
                applicant=applicant,
                created=scope.created,
            )
            with source.begin() as db:
                db.execute(text(sql), params)
            reject(lambda: snapshot(source, scope))
            with source.begin() as db:
                db.execute(text(undo), params)
        assert snapshot(source, scope) == batch

        initialize(wrong, "billing")
        with wrong.begin() as db:
            reject(lambda: stage(db, batch, scope))
        initialize(target, product)
        registry(target, product)
        m.initialize(target)
        audit = m.AuditLog.__table__
        table = m.Application.__table__
        with target.begin() as db:
            for insert in [
                organisations.insert().values(
                    tenant=str(tenant), name=scope.company, active=False
                ),
                m.Account.__table__.insert().values(tenant_id=tenant),
                accounts.insert().values(
                    id=str(uuid4()),
                    tenant=str(tenant),
                    subject=str(applicant),
                    username="sample-applicant",
                    active=False,
                    permissions=[],
                ),
                m.CustomerProfile.__table__.insert().values(
                    id=profile, tenant_id=tenant, country="Lesotho"
                ),
            ]:
                reject(lambda: stage(db, batch, scope))
                db.execute(insert)
        with target.begin() as db:
            assert stage(db, batch, scope)["inserted"] == 0
        lifecycle.initialize(target, product)
        security.initialize(target, product)

        def check_placeholder(db):
            key = db.scalar(
                select(accounts.c.id).where(accounts.c.subject == str(applicant))
            )
            assert key
            for drift in (
                accounts.update().values(issuer="fixture", external_id="linked"),
                accounts.update().values(salt="fixture"),
                sessions.insert().values(fingerprint="fixture", account=key, expires=1),
                security.members.insert().values(
                    account=key, role="reader", permissions=[], version=1
                ),
                lifecycle.tickets.insert().values(
                    digest="fixture",
                    tenant=str(tenant),
                    subject=str(other),
                    purpose="register",
                    name="sample-applicant",
                    expires=1,
                ),
                lifecycle.tickets.insert().values(
                    digest="fixture",
                    tenant=str(tenant),
                    subject=str(applicant),
                    purpose="register",
                    name="prior-applicant",
                    expires=1,
                ),
                text(
                    "ALTER TABLE product_login.account_tickets ENABLE ROW LEVEL SECURITY"
                ),
                text(
                    "ALTER TABLE product_login.security_devices RENAME TO missing_devices"
                ),
            ):
                with db.begin_nested() as simulated:
                    db.execute(drift)
                    reject(lambda: stage(db, batch, scope))
                    reject(
                        lambda: stage(db, batch, scope, apply=True, operator=operator)
                    )
                    simulated.rollback()
            # A matching username and subject in another tenant are independent.
            with db.begin_nested() as simulated:
                db.execute(
                    lifecycle.tickets.insert().values(
                        digest="other",
                        tenant=str(other),
                        subject=str(applicant),
                        purpose="register",
                        name="sample-applicant",
                        expires=1,
                    )
                )
                assert stage(db, batch, scope)["inserted"] == 0
                simulated.rollback()

        with target.begin() as db:
            check_placeholder(db)
        check_visibility(
            source,
            target,
            lambda engine: snapshot(engine, scope),
            lambda db: stage(db, batch, scope),
            lambda db: stage(db, batch, scope, apply=True, operator=operator),
        )
        with target.connect() as db:
            tx = db.begin()
            reject(lambda: stage(db, batch, scope, apply=True, operator=UUID(int=0)))
            with db.begin_nested() as orphan:
                db.execute(
                    audit.insert().values(
                        tenant_id=tenant,
                        actor_user_id=operator,
                        action="seed.application.pending.v1",
                        resource_type="application",
                        resource_id=str(tenant),
                    )
                )
                reject(lambda: stage(db, batch, scope))
                reject(lambda: stage(db, batch, scope, apply=True, operator=operator))
                orphan.rollback()
            for changes in [
                dict(apply=True),
                dict(apply=True, operator=applicant),
                dict(apply=1, operator=operator),
            ]:
                reject(lambda: stage(db, batch, scope, **changes))
            reject(lambda: stage(db, replace(batch, plan="changed"), scope))
            for dependency in (organisations, accounts):
                with db.begin_nested() as savepoint:
                    db.execute(dependency.update().values(active=True))
                    reject(lambda: stage(db, batch, scope))
                    savepoint.rollback()
            assert stage(db, batch, scope) == dict(source=1, matching=0, inserted=0)
            assert not db.execute(select(table)).all()
            db.execute(
                text(
                    "ALTER TABLE customer_operations.audit ADD CONSTRAINT fail_fixture CHECK(false)"
                )
            )
            try:
                stage(db, batch, scope, apply=True, operator=operator)
            except IntegrityError:
                pass
            else:
                raise AssertionError("Expected audit failure")
            assert not db.execute(select(table)).all()
            tx.rollback()
            tx = db.begin()
            assert (
                stage(db, batch, scope, apply=True, operator=operator)["inserted"] == 1
            )
            check_product_pin(target)
            tx.rollback()
            assert (
                not db.execute(select(table)).all()
                and not db.execute(select(audit)).all()
            )

        def attempt(_):
            with target.begin() as db:
                return stage(db, batch, scope, apply=True, operator=operator)[
                    "inserted"
                ]

        with ThreadPoolExecutor(2) as workers:
            assert sorted(workers.map(attempt, range(2))) == [0, 1]

        def verify(engine):
            with engine.begin() as db:
                check_placeholder(db)
                check_provenance(
                    db,
                    audit,
                    lambda: stage(db, batch, scope),
                    lambda: stage(db, batch, scope, apply=True, operator=operator),
                    blocked_actor=applicant,
                )
                with db.begin_nested() as simulated:
                    db.execute(accounts.update().values(permissions=["support.manage"]))
                    reject(
                        lambda: stage(db, batch, scope, apply=True, operator=operator)
                    )
                    simulated.rollback()
                reject(lambda: stage(db, batch, scope, apply=True, operator=uuid4()))
                assert stage(db, batch, scope, apply=True, operator=operator) == dict(
                    source=1, matching=1, inserted=0
                )
                # Model drift in a savepoint. No committed record is overwritten.
                for drift in (
                    table.update().values(status="approved", reviewer=operator),
                    table.update().values(applicant=other),
                    m.CustomerProfile.__table__.update().values(id=other),
                    m.TrialRequest.__table__.insert().values(
                        tenant_id=tenant, plan_code="test", period_days=14
                    ),
                ):
                    with db.begin_nested() as simulated:
                        db.execute(drift)
                        reject(
                            lambda: stage(
                                db, batch, scope, apply=True, operator=operator
                            )
                        )
                        simulated.rollback()
                changed = replace(batch, plan="different")
                reject(
                    lambda: stage(db, changed, changed, apply=True, operator=operator)
                )
                assert db.execute(
                    select(audit.c.actor_user_id, audit.c.action)
                ).one() == (operator, "seed.application.pending.v1")
                assert not db.execute(select(m.TrialRequest)).all()
                assert not db.execute(select(m.Notification)).all()
                assert db.execute(
                    select(accounts.c.active, accounts.c.permissions)
                ).one() == (False, [])
            with Session(engine) as db:
                actor = SimpleNamespace(id=applicant, is_platform_owner=False)
                row = application((db, tenant, actor))
                assert (
                    row.status == "pending"
                    and row.plan_code == scope.plan
                    and row.created_at == scope.created
                )
                for org, subject in [(other, applicant), (tenant, other)]:
                    try:
                        application(
                            (
                                db,
                                org,
                                SimpleNamespace(id=subject, is_platform_owner=False),
                            )
                        )
                    except HTTPException as exc:
                        assert exc.status_code == 404
                    else:
                        raise AssertionError("Application visible outside owner scope")

        verify(target)
        pg("pg_dump", "-Fc", "-f", "application.dump", "pending_target")
        pg(
            "pg_restore",
            "--single-transaction",
            "--exit-on-error",
            "-d",
            "pending_restore",
            "application.dump",
        )
        verify(restored)
        assert snapshot(source, scope) == batch
        for engine in (source, target, restored, wrong):
            engine.dispose()
    print(
        "Pending application v1 passed dependency, audit rollback, replay, isolation and restore checks"
    )


if __name__ == "__main__":
    run()
