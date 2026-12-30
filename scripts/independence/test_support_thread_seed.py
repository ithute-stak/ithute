"""Explicit PostgreSQL rehearsal. Run python -m scripts.independence.test_support_thread_seed."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from types import SimpleNamespace
from uuid import UUID, uuid4


def run():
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
    from .support_thread_seed import ScopeV1, snapshot, stage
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
        "Support thread v1 passed ownership, privacy, rollback, replay and restored read checks"
    )


if __name__ == "__main__":
    run()
