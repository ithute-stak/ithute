"""Explicit PostgreSQL rehearsal. Run python -m scripts.independence.test_support_thread_seed."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from types import SimpleNamespace
from uuid import UUID, uuid4


def run():
    from .test_organisation_seed import check_product_pin

    if not __debug__:
        raise RuntimeError("Assertions required")
    from sqlalchemy import select, text
    from sqlalchemy.orm import Session
    from sqlalchemy.exc import IntegrityError
    from fastapi import HTTPException
    from ithute_shared.login import initialize
    from ithute_shared.login.organisations import initialize as registry, organisations
    from ithute_shared.login.storage import accounts
    from ithute_customer_operations import storage as m
    from ithute_customer_operations.desk import CustomerDesk
    from .rehearse import disposable
    from .support_thread_seed import AssignedScopeV2, ScopeV1, snapshot, stage
    from .test_customer_profile_seed import check_visibility, check_provenance, reject

    tenant, other, ticket, user, staff, public, internal, operator = [
        uuid4() for _ in range(8)
    ]
    product = "customer_operations"
    scope = ScopeV1(tenant, ticket, (user, staff), (public, internal), (internal,))
    with disposable() as (fresh, run_pg):
        source = fresh("thread_source")
        target = fresh("thread_target")
        restored = fresh("thread_replay")
        with source.begin() as db:
            db.execute(
                text("""CREATE TABLE public.support_tickets(
                id uuid PRIMARY KEY,ticket_number text UNIQUE,tenant_id uuid,
                created_by_user_id uuid,assigned_to_user_id uuid,subject text,
                category text,description text,status text,priority text,
                created_at timestamptz,updated_at timestamptz,closed_at timestamptz)""")
            )
            db.execute(text("""CREATE TABLE public.support_ticket_messages(
                id uuid PRIMARY KEY,ticket_id uuid REFERENCES public.support_tickets,
                author_user_id uuid,author_role text,body text,is_internal boolean,
                created_at timestamptz)"""))
            for key, org, number in [
                (ticket, tenant, "T-00001"),
                (uuid4(), other, "T-00002"),
            ]:
                db.execute(
                    text("""INSERT INTO public.support_tickets VALUES (
                    :key,:number,:org,:user,:staff,'Sample ticket','general','Synthetic case',
                    'in_progress','high',now()-interval '2 days',now(),NULL)"""),
                    dict(key=key, number=number, org=org, user=user, staff=staff),
                )
            for key, owner, role, body, private in [
                (public, user, "customer", "Public fixture", False),
                (internal, staff, "platform", "Staff fixture", True),
            ]:
                db.execute(
                    text(
                        """INSERT INTO public.support_ticket_messages VALUES (
                    :key,:ticket,:owner,:role,:body,:private,now()-interval '1 day')"""
                    ),
                    dict(
                        key=key,
                        ticket=ticket,
                        owner=owner,
                        role=role,
                        body=body,
                        private=private,
                    ),
                )
        for changes in [
            dict(tenant=other),
            dict(messages=(public,)),
            dict(actors=(staff,)),
            dict(internal=()),
            dict(messages=(public, internal, internal)),
        ]:
            reject(lambda: snapshot(source, replace(scope, **changes)))
        # A privileged reader can still see rows with RLS enabled. Refuse the
        # filtered schema even when these particular fixture rows are visible.
        with source.begin() as db:
            db.execute(
                text("ALTER TABLE public.support_tickets ENABLE ROW LEVEL SECURITY")
            )
        reject(lambda: snapshot(source, scope))
        with source.begin() as db:
            db.execute(
                text("ALTER TABLE public.support_tickets DISABLE ROW LEVEL SECURITY")
            )
            db.execute(
                text(
                    "ALTER TABLE public.support_tickets DROP CONSTRAINT support_tickets_ticket_number_key"
                )
            )
        reject(lambda: snapshot(source, scope))
        with source.begin() as db:
            db.execute(
                text("ALTER TABLE public.support_tickets ADD UNIQUE (ticket_number)")
            )
            db.execute(
                text(
                    "ALTER TABLE public.support_ticket_messages DROP CONSTRAINT support_ticket_messages_ticket_id_fkey"
                )
            )
            db.execute(
                text(
                    "ALTER TABLE public.support_ticket_messages ADD CONSTRAINT checked_parent FOREIGN KEY (ticket_id) REFERENCES public.support_tickets(id) NOT VALID"
                )
            )
        reject(lambda: snapshot(source, scope))
        with source.begin() as db:
            db.execute(
                text(
                    "ALTER TABLE public.support_ticket_messages VALIDATE CONSTRAINT checked_parent"
                )
            )
        batch = snapshot(source, scope)
        assert "fixture" not in repr(batch) + repr(batch.messages)
        approval = AssignedScopeV2(
            **vars(scope),
            creator=user,
            assignee=staff,
            membership=uuid4(),
            staff_messages=((internal, staff),)
        )
        with source.begin() as db:
            for sql in (
                "CREATE TABLE public.tenants(id uuid PRIMARY KEY)",
                "CREATE TABLE public.users(id uuid PRIMARY KEY,is_active boolean,is_platform_owner boolean)",
                """CREATE TABLE public.tenant_memberships(id uuid PRIMARY KEY,
                tenant_id uuid REFERENCES public.tenants, user_id uuid REFERENCES public.users,
                status text, UNIQUE (tenant_id,user_id))""",
                "INSERT INTO public.tenants VALUES (:tenant),(:other)",
                "INSERT INTO public.users VALUES (:member,true,false),(:staff,true,true)",
                "INSERT INTO public.tenant_memberships VALUES (:membership,:tenant,:member,'active')",
                """ALTER TABLE public.support_tickets
                   ADD FOREIGN KEY(tenant_id) REFERENCES public.tenants,
                   ADD FOREIGN KEY(created_by_user_id) REFERENCES public.users,
                   ADD FOREIGN KEY(assigned_to_user_id) REFERENCES public.users""",
                "ALTER TABLE public.support_ticket_messages ADD FOREIGN KEY(author_user_id) REFERENCES public.users",
            ):
                db.execute(
                    text(sql),
                    dict(
                        tenant=tenant,
                        other=other,
                        member=user,
                        staff=staff,
                        membership=approval.membership,
                    ),
                )
        bound = snapshot(source, approval)
        assert bound.membership == approval.membership
        for changes in [
            dict(creator=staff, assignee=user),
            dict(membership=uuid4()),
            dict(staff_messages=()),
            dict(staff_messages=(public, internal)),
            dict(staff_messages=((public, staff), (internal, staff))),
            dict(staff_messages=((internal, staff), (internal, staff))),
            dict(staff_messages=((internal, user),)),
        ]:
            reject(lambda: snapshot(source, replace(approval, **changes)))
        with source.begin() as db:
            db.execute(text("""ALTER TABLE public.support_tickets
                DROP CONSTRAINT support_tickets_assigned_to_user_id_fkey,
                ADD CONSTRAINT staff_fk FOREIGN KEY (assigned_to_user_id)
                REFERENCES public.users(id) NOT VALID"""))
        reject(lambda: snapshot(source, approval))
        with source.begin() as db:
            db.execute(
                text("ALTER TABLE public.support_tickets VALIDATE CONSTRAINT staff_fk")
            )
        assert snapshot(source, approval) == bound
        for fault in (
            "UPDATE public.users SET is_active=false WHERE is_platform_owner",
            "UPDATE public.users SET is_active=false WHERE NOT is_platform_owner",
            "UPDATE public.users SET is_active=false",
            "UPDATE public.users SET is_platform_owner=false",
            "UPDATE public.tenant_memberships SET status='suspended'",
            "UPDATE public.tenant_memberships SET tenant_id=:other",
            "UPDATE public.support_tickets SET assigned_to_user_id=created_by_user_id, created_by_user_id=assigned_to_user_id",
            "UPDATE public.support_ticket_messages SET author_role='customer' WHERE is_internal",
            "ALTER TABLE public.users ENABLE ROW LEVEL SECURITY",
        ):
            with source.begin() as db:
                db.execute(text(fault), dict(other=other))
            reject(lambda: snapshot(source, approval))
            with source.begin() as db:
                for reset in (
                    "UPDATE public.users SET is_active=true,is_platform_owner=(id=:staff)",
                    "UPDATE public.tenant_memberships SET tenant_id=:tenant,status='active'",
                    "UPDATE public.support_tickets SET assigned_to_user_id=:staff,created_by_user_id=:member",
                    "UPDATE public.support_ticket_messages SET author_role='platform' WHERE is_internal",
                    "ALTER TABLE public.users DISABLE ROW LEVEL SECURITY",
                ):
                    db.execute(
                        text(reset), dict(staff=staff, member=user, tenant=tenant)
                    )
            assert snapshot(source, approval) == bound
        reviewer = uuid4()
        team = replace(
            approval,
            actors=(user, staff, reviewer),
            staff_messages=((internal, reviewer),),
        )
        with source.begin() as db:
            db.execute(
                text("INSERT INTO public.users VALUES (:id,true,false)"),
                {"id": reviewer},
            )
            db.execute(
                text(
                    "UPDATE public.support_ticket_messages SET author_user_id=:id WHERE is_internal"
                ),
                {"id": reviewer},
            )
        reject(lambda: snapshot(source, team))
        with source.begin() as db:
            db.execute(
                text("UPDATE public.users SET is_platform_owner=true WHERE id=:id"),
                {"id": reviewer},
            )
        reject(lambda: snapshot(source, approval))
        reviewed = snapshot(source, team)
        with source.begin() as db:
            db.execute(
                text(
                    "UPDATE public.support_ticket_messages SET author_user_id=:id WHERE is_internal"
                ),
                {"id": staff},
            )
        reject(lambda: snapshot(source, team))
        initialize(target, product)
        registry(target, product)
        m.initialize(target)
        with target.begin() as db:
            db.execute(
                organisations.insert().values(
                    tenant=str(tenant), name="Thread fixture", active=False
                )
            )
            db.execute(m.Account.__table__.insert().values(tenant_id=tenant))
            for org, actor in [(tenant, user), (other, staff), (tenant, staff)]:
                if org == tenant and actor == staff:
                    reject(lambda: stage(db, batch, scope))
                db.execute(
                    accounts.insert().values(
                        id=str(uuid4()),
                        tenant=str(org),
                        subject=str(actor),
                        username="fixture-" + str(actor),
                        active=False,
                        permissions=[],
                    )
                )
        audit = m.AuditLog.__table__
        # A separate reviewer must already have an inactive, grant-free subject.
        with target.begin() as db:
            reject(lambda: stage(db, reviewed, team))
            db.execute(
                accounts.insert().values(
                    id=str(uuid4()),
                    tenant=str(tenant),
                    subject=str(reviewer),
                    username="reviewer-fixture",
                    active=False,
                    permissions=[],
                )
            )
        reviewer_row = accounts.c.subject == str(reviewer)
        with target.connect() as db:
            tx = db.begin()
            reject(lambda: stage(db, reviewed, team, apply=True, operator=reviewer))
            assert stage(db, reviewed, team, apply=True, operator=operator)["inserted"]
            assert stage(db, reviewed, team, apply=True, operator=operator)["matching"]
            assert (
                db.scalar(
                    select(m.SupportTicketMessage.author_user_id).where(
                        m.SupportTicketMessage.id == internal
                    )
                )
                == reviewer
            )
            # A concurrent grant must not slip in between the actor check and commit.
            from sqlalchemy.exc import OperationalError

            try:
                with target.begin() as writer:
                    writer.execute(text("SET LOCAL lock_timeout='400ms'"))
                    writer.execute(
                        accounts.update()
                        .where(reviewer_row)
                        .values(permissions=["customer.read"])
                    )
            except OperationalError as err:
                assert err.orig.sqlstate == "55P03"
            else:
                raise AssertionError("Import lost reviewer lock")
            tx.rollback()
        with target.begin() as db:
            db.execute(accounts.update().where(reviewer_row).values(active=True))
            reject(lambda: stage(db, reviewed, team, apply=True, operator=operator))
            db.execute(
                accounts.update()
                .where(reviewer_row)
                .values(active=False, permissions=["customer.read"])
            )
            reject(lambda: stage(db, reviewed, team, apply=True, operator=operator))
            db.execute(accounts.update().where(reviewer_row).values(permissions=[]))
            with db.begin_nested() as drift:
                db.execute(
                    accounts.update().where(reviewer_row).values(external_id="linked")
                )
                reject(lambda: stage(db, reviewed, team))
                reject(lambda: stage(db, reviewed, team, apply=True, operator=operator))
                # This reviewer is not a participant in the original unassigned thread.
                stage(db, batch, scope)
                drift.rollback()
            assert not db.execute(select(audit)).all()
            assert not db.execute(select(m.SupportTicket)).all()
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
            reject(lambda: stage(db, batch, scope, apply=True, operator=staff))
            with db.begin_nested() as orphan:
                db.execute(
                    audit.insert().values(
                        tenant_id=tenant,
                        actor_user_id=operator,
                        action="support.thread.seed.v1",
                        resource_type="support_ticket",
                        resource_id=str(ticket),
                    )
                )
                reject(lambda: stage(db, batch, scope))
                reject(lambda: stage(db, batch, scope, apply=True, operator=operator))
                orphan.rollback()
            reject(lambda: stage(db, batch, scope, apply=True))
            reject(lambda: stage(db, batch, approval))
            reject(lambda: stage(db, bound, scope))
            reject(lambda: stage(db, replace(bound, membership=uuid4()), approval))
            switched = replace(
                bound,
                ticket=replace(
                    bound.ticket, created_by_user_id=staff, assigned_to_user_id=user
                ),
            )
            reject(lambda: stage(db, switched, approval, apply=True, operator=operator))
            forged = tuple(
                replace(row, author_user_id=user) if row.is_internal else row
                for row in bound.messages
            )
            reject(
                lambda: stage(
                    db,
                    replace(bound, messages=forged),
                    approval,
                    apply=True,
                    operator=operator,
                )
            )
            with db.begin_nested() as exercise:
                assert stage(db, bound, approval, apply=True, operator=operator)[
                    "inserted"
                ]
                assert stage(db, bound, approval)["matching"]
                exercise.rollback()
            plan = stage(db, batch, scope)
            assert plan == dict(
                tickets=1, messages=2, internal=1, matching=False, inserted=False
            )
            assert not db.execute(select(m.SupportTicket)).all()
            for changes in [
                dict(status="invalid"),
                dict(tenant_id=other),
                dict(assigned_to_user_id=uuid4()),
            ]:
                reject(
                    lambda: stage(
                        db,
                        replace(batch, ticket=replace(batch.ticket, **changes)),
                        scope,
                    )
                )
            for changes in [dict(ticket_id=uuid4()), dict(is_internal=False)]:
                changed = tuple(
                    replace(row, **changes) if row.id == internal else row
                    for row in batch.messages
                )
                reject(lambda: stage(db, replace(batch, messages=changed), scope))
            assert stage(db, batch, scope, apply=True, operator=operator)["inserted"]
            check_product_pin(target)
            tx.rollback()
            for table in [audit, m.SupportTicket, m.SupportTicketMessage]:
                assert not db.execute(select(table)).all()

        # Existing partial aggregates, including a matching number on another
        # ticket, require investigation. Never complete them implicitly.
        for key in (ticket, uuid4()):
            with target.connect() as db:
                tx = db.begin()
                db.execute(
                    m.SupportTicket.__table__.insert().values(
                        vars(replace(batch.ticket, id=key))
                    )
                )
                reject(lambda: stage(db, batch, scope, apply=True, operator=operator))
                assert not db.execute(select(m.SupportTicketMessage)).all()
                assert not db.execute(select(audit)).all()
                tx.rollback()

        # Force a child insert failure only in this disposable transaction.
        with target.connect() as db:
            tx = db.begin()
            db.execute(text("""ALTER TABLE customer_operations.support_ticket_messages
                 ADD CONSTRAINT fixture_visibility CHECK (NOT is_internal)"""))
            try:
                stage(db, batch, scope, apply=True, operator=operator)
            except IntegrityError as exc:
                assert exc.orig.sqlstate == "23514"
            else:
                raise AssertionError("Expected a simulated child insert failure")
            for table in (m.SupportTicket, m.SupportTicketMessage, audit):
                assert not db.execute(select(table)).all()
            tx.rollback()

        def attempt(_):
            with target.begin() as db:
                return stage(db, batch, scope, apply=True, operator=operator)[
                    "inserted"
                ]

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(attempt, [1, 2])) == [False, True]
        with target.connect() as db:
            tx = db.begin()
            altered = replace(batch, ticket=replace(batch.ticket, subject="changed"))
            reject(lambda: stage(db, altered, scope, apply=True, operator=operator))
            changed = tuple(replace(row, body="changed") for row in batch.messages)
            reject(
                lambda: stage(
                    db,
                    replace(batch, messages=changed),
                    scope,
                    apply=True,
                    operator=operator,
                )
            )
            db.execute(
                accounts.update()
                .where(accounts.c.tenant == str(tenant))
                .values(active=True)
            )
            reject(lambda: stage(db, batch, scope, apply=True, operator=operator))
            tx.rollback()

        def verify(engine):
            with engine.begin() as db:
                reject(lambda: stage(db, bound, approval, apply=True, operator=uuid4()))
                reject(lambda: stage(db, batch, scope, apply=True, operator=uuid4()))
                assert stage(db, bound, approval, apply=True, operator=operator)[
                    "matching"
                ]
                with db.begin_nested() as simulated:
                    db.execute(
                        m.TicketContext.__table__.insert().values(
                            ticket_id=scope.ticket,
                            product="hosting",
                            reference=uuid4(),
                            linked_by=staff,
                        )
                    )
                    reject(lambda: stage(db, batch, scope))
                    reject(
                        lambda: stage(db, batch, scope, apply=True, operator=operator)
                    )
                    simulated.rollback()
                check_provenance(
                    db,
                    audit,
                    lambda: stage(db, batch, scope),
                    lambda: stage(db, batch, scope, apply=True, operator=operator),
                    blocked_actor=staff,
                )
                with db.begin_nested() as simulated:
                    db.execute(accounts.update().values(permissions=["support.manage"]))
                    reject(
                        lambda: stage(db, batch, scope, apply=True, operator=operator)
                    )
                    simulated.rollback()
                assert stage(db, batch, scope, apply=True, operator=operator)[
                    "matching"
                ]
                assert (
                    db.execute(select(audit.c.actor_user_id)).scalar_one() == operator
                )
                assert not any(db.scalars(select(accounts.c.active)))
                assert all(not p for p in db.scalars(select(accounts.c.permissions)))
            with Session(engine) as session:
                desk = CustomerDesk(m)
                for privileged in (False, True):
                    actor = SimpleNamespace(is_platform_owner=privileged)
                    result = desk.get_ticket(tenant, ticket, session, actor)
                    assert result["assigned_to_user_id"] == str(staff)
                    assert {row["body"] for row in result["messages"]} == (
                        {"Public fixture", "Staff fixture"}
                        if privileged
                        else {"Public fixture"}
                    )
                    try:
                        desk.get_ticket(other, ticket, session, actor)
                    except HTTPException as error:
                        assert error.status_code == 404
                    else:
                        raise AssertionError("Cross-tenant thread returned")

        verify(target)
        run_pg("pg_dump", "-Fc", "-f", "thread.dump", "thread_target")
        run_pg(
            "pg_restore",
            "--single-transaction",
            "--exit-on-error",
            "-d",
            "thread_replay",
            "thread.dump",
        )
        verify(restored)
        assert snapshot(source, scope) == batch
        for engine in (source, target, restored):
            engine.dispose()
    print(
        "Support thread v1 and assigned v2 passed multi-author checks, reviewer lock, ownership, privacy, rollback, replay and restored read checks"
    )


if __name__ == "__main__":
    run()
