"""Run explicitly using python -m scripts.independence.test_domain_order_seed."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from threading import Barrier
from types import SimpleNamespace
from uuid import UUID, uuid4


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from sqlalchemy import select, text, func
    from sqlalchemy.exc import IntegrityError, OperationalError
    from sqlalchemy.orm import Session
    from fastapi import HTTPException
    from ithute_domains import storage as m
    from ithute_domains.service import RegistrarReceipt, reconcile_order
    from ithute_shared.login import initialize
    from ithute_shared.login.organisations import initialize as registry, organisations
    from ithute_shared.login.storage import accounts
    from .domain_order_seed import ClosedOrderV1, snapshot, stage
    from .rehearse import disposable
    from .test_customer_profile_seed import check_visibility, reject

    tenant, user, membership, order, operator, other = [uuid4() for _ in range(6)]
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    approved = ClosedOrderV1(
        order,
        tenant,
        "Synthetic",
        user,
        membership,
        "disposable.invalid",
        1,
        "canceled",
        now,
    )
    params = dict(t=tenant, u=user, m=membership, k=order, created=now, other=other)
    with disposable() as (fresh, pg):
        source, target, wrong, restored = [
            fresh("orders_" + n) for n in ("source", "target", "wrong", "restored")
        ]
        with source.begin() as db:
            db.execute(text("""CREATE TABLE public.tenants(
                id uuid primary key, name text, status text, approved_at timestamptz,
                rejected_at timestamptz, rejection_reason text)"""))
            db.execute(text("""CREATE TABLE public.users(
                id uuid primary key, is_active boolean, created_at timestamptz)"""))
            db.execute(text("""CREATE TABLE public.tenant_memberships(
                id uuid primary key, user_id uuid references public.users,
                tenant_id uuid references public.tenants, status text, created_at timestamptz,
                CONSTRAINT membership_pair UNIQUE (tenant_id, user_id))"""))
            db.execute(text("""CREATE TABLE public.domain_orders(
                id uuid primary key, tenant_id uuid references public.tenants,
                reseller_id uuid, domain_name varchar(253), operation varchar(32),
                years integer, provider varchar(40), provider_order_id varchar(120),
                status varchar(32), response_json text, created_by_user_id uuid references public.users,
                created_at timestamptz)"""))
            db.execute(
                text(
                    "INSERT INTO public.tenants VALUES (:t,'Synthetic','active',:created,NULL,NULL)"
                ),
                params,
            )
            db.execute(
                text("INSERT INTO public.users VALUES (:u,true,:created)"), params
            )
            db.execute(
                text(
                    "INSERT INTO public.tenant_memberships VALUES (:m,:u,:t,'active',:created)"
                ),
                params,
            )
            db.execute(
                text(
                    """INSERT INTO public.domain_orders VALUES
                (:k,:t,NULL,'disposable.invalid','register',1,'manual',NULL,'canceled',NULL,:u,:created)"""
                ),
                params,
            )
        batch = snapshot(source, approved)
        assert batch == approved and approved.domain not in repr(batch)
        for change in (
            dict(tenant=other),
            dict(membership=other),
            dict(creator=other),
            dict(years=True),
            dict(status="completed"),
            dict(years=2),
        ):
            reject(lambda: snapshot(source, replace(approved, **change)))
        for change, restore in (
            (
                "CREATE TABLE public.unmapped (parent uuid REFERENCES public.domain_orders(id))",
                "DROP TABLE public.unmapped",
            ),
            (
                "ALTER TABLE public.domain_orders ADD CONSTRAINT composite_creator "
                "FOREIGN KEY (reseller_id, created_by_user_id) "
                "REFERENCES public.tenant_memberships(tenant_id, user_id)",
                "ALTER TABLE public.domain_orders DROP CONSTRAINT composite_creator",
            ),
            (
                "ALTER TABLE public.domain_orders ADD CONSTRAINT duplicate_creator FOREIGN KEY (created_by_user_id) REFERENCES public.users(id)",
                "ALTER TABLE public.domain_orders DROP CONSTRAINT duplicate_creator",
            ),
            (
                "ALTER TABLE public.domain_orders DROP CONSTRAINT domain_orders_created_by_user_id_fkey",
                "ALTER TABLE public.domain_orders ADD FOREIGN KEY (created_by_user_id) REFERENCES public.users(id)",
            ),
            (
                "ALTER TABLE public.tenant_memberships DROP CONSTRAINT membership_pair",
                "ALTER TABLE public.tenant_memberships ADD CONSTRAINT membership_pair UNIQUE (tenant_id, user_id)",
            ),
            (
                "CREATE TABLE public.inherited_orders () INHERITS (public.domain_orders)",
                "DROP TABLE public.inherited_orders",
            ),
            (
                "ALTER TABLE public.users ENABLE ROW LEVEL SECURITY",
                "ALTER TABLE public.users DISABLE ROW LEVEL SECURITY",
            ),
            (
                "ALTER TABLE public.domain_orders DROP CONSTRAINT domain_orders_pkey",
                "ALTER TABLE public.domain_orders ADD PRIMARY KEY (id)",
            ),
        ):
            with source.begin() as db:
                db.execute(text(change))
            reject(lambda: snapshot(source, approved))
            with source.begin() as db:
                db.execute(text(restore))
            assert snapshot(source, approved) == batch

        for mutation in (
            "UPDATE public.users SET is_active=false",
            "UPDATE public.tenants SET status='suspended'",
            "UPDATE public.tenant_memberships SET status='suspended'",
            "UPDATE public.tenant_memberships SET created_at=created_at+interval '1 day'",
            "UPDATE public.domain_orders SET status='processing'",
            "UPDATE public.domain_orders SET operation='renew'",
            "UPDATE public.domain_orders SET provider='fixture'",
            "UPDATE public.domain_orders SET provider_order_id='external'",
            "UPDATE public.domain_orders SET reseller_id=:other",
            "UPDATE public.domain_orders SET response_json='{}'",
            """INSERT INTO public.domain_orders VALUES
                (:other,:t,NULL,'DISPOSABLE.INVALID.','register',1,'manual',NULL,'failed',NULL,:u,:created)""",
        ):
            with source.begin() as db:
                db.execute(text(mutation), params)
            reject(lambda: snapshot(source, approved))
            with source.begin() as db:
                # Reset only this generated source fixture for the next case.
                db.execute(
                    text("DELETE FROM public.domain_orders WHERE id=:other"), params
                )
                db.execute(text("UPDATE public.users SET is_active=true"))
                db.execute(text("UPDATE public.tenants SET status='active'"))
                db.execute(
                    text(
                        "UPDATE public.tenant_memberships SET status='active',created_at=:created"
                    ),
                    params,
                )
                db.execute(text("""UPDATE public.domain_orders SET operation='register',
                    status='canceled', provider='manual', provider_order_id=NULL,
                    reseller_id=NULL, response_json=NULL"""))
            assert snapshot(source, approved) == batch

        with source.begin() as db:
            db.execute(text("UPDATE public.domain_orders SET status='failed'"))
        failed = replace(approved, status="failed")
        assert snapshot(source, failed) == failed
        reject(lambda: snapshot(source, approved))
        with source.begin() as db:
            db.execute(text("UPDATE public.domain_orders SET status='canceled'"))

        initialize(wrong, "billing")
        initialize(target, "domains")
        registry(target, "domains")
        m.initialize(target)

        def apply(db):
            return stage(db, batch, approved, apply=True, operator=operator)

        with wrong.begin() as db:
            reject(lambda: apply(db))
        with target.connect() as db:
            reject(lambda: apply(db))
        with target.begin() as db:
            reject(lambda: apply(db))
            db.execute(
                organisations.insert().values(
                    tenant=str(tenant), name="Synthetic", active=False
                )
            )
            reject(lambda: apply(db))
            db.execute(m.Account.__table__.insert().values(tenant_id=tenant))
            reject(lambda: apply(db))
            db.execute(
                accounts.insert().values(
                    id=str(uuid4()),
                    tenant=str(tenant),
                    subject=str(user),
                    username="fixture",
                    active=False,
                    permissions=[],
                )
            )
            reject(lambda: stage(db, batch, approved, apply=True, operator=user))
            reject(lambda: stage(db, batch, approved, apply=1, operator=operator))
            reject(lambda: stage(db, replace(batch, years=2), approved))
            assert stage(db, batch, approved) == dict(source=1, matched=0, inserted=0)
        check_visibility(
            source,
            target,
            lambda engine: snapshot(engine, approved),
            lambda db: stage(db, batch, approved),
            lambda db: stage(db, batch, approved, apply=True, operator=operator),
        )
        for table in (accounts, organisations):
            with target.begin() as db:
                db.execute(table.update().values(active=True))
                reject(lambda: apply(db))
                db.rollback()
        with target.begin() as db:
            db.execute(accounts.update().values(permissions=["domains.manage"]))
            reject(lambda: apply(db))
            assert not db.execute(select(m.DomainOrder.id)).all()
            db.rollback()
        # A matching row count alone cannot prove a safe destination.
        for change in (
            "ALTER TABLE product_login.deployment ENABLE ROW LEVEL SECURITY",
            "ALTER TABLE product_login.organisations DROP CONSTRAINT organisations_pkey",
            "ALTER TABLE product_login.accounts DROP CONSTRAINT accounts_tenant_subject_key",
            "CREATE TABLE public.other_users () INHERITS (product_login.accounts)",
            "ALTER TABLE domains.accounts ENABLE ROW LEVEL SECURITY",
            "ALTER TABLE domains.audit ENABLE ROW LEVEL SECURITY",
            "CREATE TABLE public.unmapped (parent uuid REFERENCES domains.orders(id))",
            "CREATE TABLE public.inherited () INHERITS (domains.orders)",
            "CREATE TRIGGER unexpected BEFORE UPDATE ON domains.orders "
            "FOR EACH ROW EXECUTE FUNCTION suppress_redundant_updates_trigger()",
            "ALTER TABLE domains.audit DROP CONSTRAINT audit_pkey",
        ):
            with target.begin() as db:
                db.execute(text(change))
                reject(lambda: stage(db, batch, approved))
                reject(lambda: apply(db))
                assert not db.execute(select(m.DomainOrder.id)).all()
                assert not db.execute(select(m.Audit.id)).all()
                db.rollback()
        with target.begin() as db:
            db.execute(text("SET LOCAL lock_timeout = '8s'"))
            assert apply(db)["inserted"] == 1
            assert db.scalar(text("SHOW lock_timeout")) == "8s"
            with target.begin() as competitor:
                competitor.execute(text("SET LOCAL lock_timeout = '250ms'"))
                try:
                    competitor.execute(
                        text("INSERT INTO product_login.deployment VALUES ('other')")
                    )
                except OperationalError as error:
                    assert error.orig.sqlstate == "55P03"
                    competitor.rollback()
                else:
                    raise AssertionError("Product identity could change during import")
            # A competing writer must not be able to attach new state after
            # reconciliation and before the caller decides whether to commit.
            with target.begin() as competitor:
                try:
                    competitor.execute(
                        text("LOCK TABLE domains.orders IN ROW EXCLUSIVE MODE NOWAIT")
                    )
                except OperationalError as error:
                    assert error.orig.sqlstate == "55P03"
                    competitor.rollback()
                else:
                    raise AssertionError("Competing write lock was granted")
            db.rollback()
        with target.begin() as db:
            db.execute(text("ALTER TABLE domains.audit ADD CHECK (false)"))
            try:
                apply(db)
            except IntegrityError:
                assert not db.execute(select(m.DomainOrder.id)).all()
                assert not db.execute(select(m.Audit.id)).all()
            else:
                raise AssertionError("Audit failure must roll back the order")
            db.rollback()
        with target.begin() as db:
            assert (
                stage(db, failed, failed, operator=operator, apply=True)["inserted"]
                == 1
            )
            reject(lambda: apply(db))
            db.rollback()
        history_case(fresh, pg, approved, operator)
        multi_creator_case(fresh, pg, approved, operator)
        ready = Barrier(2)

        def concurrent(_):
            with target.begin() as db:
                ready.wait(timeout=15)
                return apply(db)["inserted"]

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(concurrent, range(2))) == [0, 1]
        for table, changes in (
            (m.DomainOrder, dict(id=other)),
            (m.DomainOrder, dict(tenant_id=other)),
            (m.DomainOrder, dict(years=2)),
            (m.Audit, dict(details={})),
        ):
            with target.begin() as db:
                db.execute(table.__table__.update().values(**changes))
                reject(lambda: apply(db))
                db.rollback()

        def verify(engine):
            with engine.begin() as db:
                reject(lambda: stage(db, batch, approved, apply=True, operator=uuid4()))
                assert apply(db) == dict(source=1, matched=1, inserted=0)
                for table in m.Base.metadata.tables.values():
                    count = db.scalar(select(func.count()).select_from(table))
                    assert count == int(table.name in ("accounts", "orders", "audit"))
                assert db.execute(
                    select(accounts.c.active, accounts.c.permissions)
                ).one() == (False, [])
                assert db.scalar(select(organisations.c.active)) is False
            receipt = RegistrarReceipt(
                tenant,
                order,
                batch.domain,
                "register",
                1,
                "fixture",
                "example",
                "completed",
            )
            with Session(engine) as db:
                try:
                    reconcile_order(db, tenant, SimpleNamespace(id=operator), receipt)
                except HTTPException as exc:
                    assert exc.status_code == 409
                else:
                    raise AssertionError("Closed order reopened")

        verify(target)
        pg("pg_dump", "-Fc", "-f", "fixture.dump", "orders_target")
        pg(
            "pg_restore",
            "--single-transaction",
            "--exit-on-error",
            "-d",
            "orders_restored",
            "fixture.dump",
        )
        verify(restored)
        assert snapshot(source, approved) == batch
        for engine in (source, target, wrong, restored):
            engine.dispose()
    print(
        "Closed manual order v1 passed dependency, conflict, audit rollback, replay and restore"
    )


def copy_fixture(fresh, pg, prefix):
    # Clone only this disposable fixture, before the original v1 replay race.
    source, target, restored = [
        fresh(prefix + key) for key in ("source", "target", "restored")
    ]
    for key in ("source", "target"):
        pg("pg_dump", "-Fc", "-f", key + ".dump", "orders_" + key)
        pg(
            "pg_restore",
            "--single-transaction",
            "--exit-on-error",
            "-d",
            prefix + key,
            key + ".dump",
        )
    return source, target, restored


def history_case(fresh, pg, first, operator):
    from sqlalchemy import select, text, func
    from sqlalchemy.exc import IntegrityError
    from ithute_domains import storage as m
    from .domain_order_seed import (
        ACTION,
        RegistrationHistoryV1,
        snapshot_history,
        stage_history,
        stage,
    )
    from .test_customer_profile_seed import check_visibility, reject

    source, target, restored = copy_fixture(fresh, pg, "history_")
    second = replace(
        first, key=uuid4(), domain="second.invalid", years=2, status="failed"
    )
    approved = RegistrationHistoryV1((first, second))
    reject(lambda: snapshot_history(source, approved))
    with source.begin() as db:
        db.execute(
            text("""INSERT INTO public.domain_orders
            SELECT :new, tenant_id, NULL, 'second.invalid', operation, 2, provider,
                   NULL, 'failed', NULL, created_by_user_id, created_at
            FROM public.domain_orders WHERE id=:original"""),
            dict(new=second.key, original=first.key),
        )
    batch = snapshot_history(source, approved)
    assert batch == approved and second.domain not in repr(batch)
    for orders in (
        (),
        (first,),
        (first, first),
        (first, replace(second, domain=first.domain)),
        (first, replace(second, tenant=uuid4())),
        (first, replace(second, creator=uuid4())),
        (first, replace(second, membership=uuid4())),
        (first, replace(second, years=3)),
    ):
        reject(lambda: snapshot_history(source, RegistrationHistoryV1(orders)))
    with source.begin() as db:
        db.execute(
            text("UPDATE public.domain_orders SET operation='renew' WHERE id=:key"),
            dict(key=second.key),
        )
    reject(lambda: snapshot_history(source, approved))
    with source.begin() as db:
        db.execute(
            text("UPDATE public.domain_orders SET operation='register' WHERE id=:key"),
            dict(key=second.key),
        )

    def apply(db):
        return stage_history(db, batch, approved, operator=operator, apply=True)

    def preview(db):
        return stage_history(db, batch, approved)

    def counts(db):
        return tuple(
            db.scalar(select(func.count()).select_from(table))
            for table in (m.DomainOrder, m.Audit)
        )

    check_visibility(
        source,
        target,
        lambda engine: snapshot_history(engine, approved),
        preview,
        apply,
    )
    with target.begin() as db:
        assert preview(db) == dict(source=2, matched=0, inserted=0)
        reject(
            lambda: stage_history(
                db, batch, approved, operator=first.creator, apply=True
            )
        )
        reject(
            lambda: stage_history(
                db,
                RegistrationHistoryV1((first,)),
                approved,
                operator=operator,
                apply=True,
            )
        )
        assert counts(db) == (0, 0)
        assert apply(db)["inserted"] == 2
        assert counts(db) == (2, 2)
        db.rollback()
    with target.begin() as db:
        assert counts(db) == (0, 0)
        db.execute(
            text("ALTER TABLE domains.audit ADD CHECK (details->>'status' <> 'failed')")
        )
        try:
            apply(db)
        except IntegrityError as error:
            assert error.orig.sqlstate == "23514"
            assert counts(db) == (0, 0)
        else:
            raise AssertionError("Second audit failure did not abort both orders")
        db.rollback()
    with target.begin() as db:
        stage(db, first, first, operator=operator, apply=True)
        reject(lambda: preview(db))
        reject(lambda: apply(db))
        assert counts(db) == (1, 1)
        db.rollback()
    with target.begin() as db:
        db.execute(
            m.Audit.__table__.insert().values(
                tenant_id=first.tenant,
                resource=uuid4(),
                actor=operator,
                action=ACTION,
                details={},
            )
        )
        reject(lambda: apply(db))
        assert counts(db) == (0, 1)
        db.rollback()

    with target.begin() as db:
        # A different audit action on the second order is history too.
        db.execute(
            m.Audit.__table__.insert().values(
                tenant_id=first.tenant,
                resource=second.key,
                actor=operator,
                action="receipt.reviewed",
                details={},
            )
        )
        reject(lambda: preview(db))
        reject(lambda: apply(db))
        assert counts(db) == (0, 1)
        db.rollback()

    barrier = Barrier(2)

    def race(_):
        with target.begin() as db:
            barrier.wait(timeout=15)
            return apply(db)["inserted"]

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(race, range(2))) == [0, 2]
    pg("pg_dump", "-Fc", "-f", "history.dump", "history_target")
    pg(
        "pg_restore",
        "--single-transaction",
        "--exit-on-error",
        "-d",
        "history_restored",
        "history.dump",
    )
    for engine in (target, restored):
        with engine.begin() as db:
            reject(
                lambda: stage_history(db, batch, approved, apply=True, operator=uuid4())
            )
            assert preview(db) == apply(db) == dict(source=2, matched=2, inserted=0)
            assert set(db.scalars(select(m.DomainOrder.id))) == {first.key, second.key}
            assert counts(db) == (2, 2)
            for actor in (UUID(int=0), uuid4(), first.creator):
                with db.begin_nested() as changed:
                    db.execute(
                        m.Audit.__table__.update()
                        .where(m.Audit.resource == second.key)
                        .values(actor=actor)
                    )
                    reject(lambda: preview(db))
                    reject(lambda: apply(db))
                    changed.rollback()
            with db.begin_nested() as changed:
                db.execute(
                    m.DomainOrder.__table__.update()
                    .where(m.DomainOrder.id == second.key)
                    .values(years=3)
                )
                reject(lambda: apply(db))
                changed.rollback()
            assert apply(db)["matched"] == 2
    assert snapshot_history(source, approved) == batch
    for engine in (source, target, restored):
        engine.dispose()
    print(
        "Tenant history v1 passed complete inventory, partial replay, second audit rollback, race and restore"
    )


def multi_creator_case(fresh, pg, first, operator):
    from datetime import timedelta
    from sqlalchemy import select, text, func
    from sqlalchemy.exc import IntegrityError
    from ithute_domains import storage as m
    from ithute_shared.login.storage import accounts
    from .domain_order_seed import (
        ACTION,
        HISTORY_ACTION,
        RegistrationCreatorV2,
        RegistrationHistoryV1,
        RegistrationHistoryV2,
        snapshot_history,
        stage_history,
        stage,
    )
    from .test_customer_profile_seed import check_visibility, reject

    source, target, restored = copy_fixture(fresh, pg, "multi_")
    start = first.created
    later = start + timedelta(days=1)
    second = replace(
        first,
        key=uuid4(),
        creator=uuid4(),
        membership=uuid4(),
        domain="second.invalid",
        status="failed",
        created=later,
    )
    third = replace(first, key=uuid4(), domain="third.invalid", created=later)
    admin = RegistrationCreatorV2(
        first.creator, first.membership, "tenant_admin", start, start
    )
    dns = RegistrationCreatorV2(
        second.creator, second.membership, "dns_admin", start, later
    )
    approved = RegistrationHistoryV2(
        (first, second, third), (admin, dns), start, later, operator
    )
    params = dict(
        u=second.creator,
        m=second.membership,
        t=first.tenant,
        k=second.key,
        a=third.key,
        owner=first.creator,
        start=start,
        later=later,
    )
    with source.begin() as db:
        db.execute(text("ALTER TABLE public.tenant_memberships ADD COLUMN role text"))
        db.execute(text("UPDATE public.tenant_memberships SET role='tenant_admin'"))
        db.execute(text("INSERT INTO public.users VALUES (:u,true,:start)"), params)
        db.execute(
            text("""
            INSERT INTO public.tenant_memberships VALUES (:m,:u,:t,'active',:later,'dns_admin')
        """),
            params,
        )
        db.execute(
            text("""
            INSERT INTO public.domain_orders VALUES
            (:k,:t,NULL,'second.invalid','register',1,'manual',NULL,'failed',NULL,:u,:later),
            (:a,:t,NULL,'third.invalid','register',1,'manual',NULL,'canceled',NULL,:owner,:later)
        """),
            params,
        )
    batch = snapshot_history(source, approved)
    assert batch == approved and second.domain not in repr(batch)
    reject(lambda: snapshot_history(source, RegistrationHistoryV1(batch.orders)))
    for change in (
        dict(orders=(first, second)),
        dict(orders=(first, second, second)),
        dict(orders=(first, second, replace(third, tenant=uuid4()))),
        dict(orders=(first, second, replace(third, domain=second.domain))),
        dict(orders=(first, replace(second, membership=first.membership), third)),
        dict(operator=second.creator),
        dict(operator=UUID(int=0)),
        dict(captured=start),
        dict(captured=later.replace(tzinfo=None)),
        dict(approved_at=start - timedelta(days=1)),
        dict(creators=(admin,)),
        dict(creators=(admin, dns, replace(dns, creator=uuid4(), membership=uuid4()))),
        dict(creators=(admin, replace(dns, creator=first.creator))),
        dict(creators=(admin, replace(dns, membership=first.membership))),
        dict(creators=(admin, replace(dns, role="member"))),
        dict(creators=(admin, replace(dns, role="tenant_admin"))),
        dict(creators=(admin, replace(dns, joined=start))),
    ):
        reject(lambda: snapshot_history(source, replace(approved, **change)))
    # Even a replacement role with dns.manage is different from the reviewed role.
    for field, invalid, original in [
        ("role", "tenant_admin", "dns_admin"),
        ("status", "suspended", "active"),
        ("created_at", start, later),
    ]:

        def change(value):
            with source.begin() as db:
                db.execute(
                    text(
                        f"UPDATE public.tenant_memberships SET {field}=:value WHERE id=:m"
                    ),
                    dict(value=value, m=dns.membership),
                )

        change(invalid)
        reject(lambda: snapshot_history(source, approved))
        change(original)
    assert snapshot_history(source, approved) == batch

    def preview(db):
        return stage_history(db, batch, approved)

    def apply(db):
        return stage_history(db, batch, approved, apply=True, operator=operator)

    def counts(db):
        return tuple(
            db.scalar(select(func.count()).select_from(table))
            for table in (m.DomainOrder, m.Audit)
        )

    with target.begin() as db:
        # Missing second creator must also roll back the first insert.
        reject(lambda: apply(db))
        assert counts(db) == (0, 0)
        db.execute(
            accounts.insert().values(
                id=str(uuid4()),
                tenant=str(first.tenant),
                subject=str(second.creator),
                username="fixture-second",
                active=False,
                permissions=[],
            )
        )
    check_visibility(
        source,
        target,
        lambda engine: snapshot_history(engine, approved),
        preview,
        apply,
    )
    with target.begin() as db:
        assert preview(db) == dict(source=3, matched=0, inserted=0)
        for actor in (first.creator, second.creator, uuid4(), None):
            reject(
                lambda: stage_history(db, batch, approved, apply=True, operator=actor)
            )
        reject(lambda: stage_history(db, batch, replace(approved, operator=uuid4())))
        for drift in (dict(active=True), dict(permissions=["domains.manage"])):
            with db.begin_nested() as test:
                db.execute(
                    accounts.update()
                    .where(accounts.c.subject == str(second.creator))
                    .values(**drift)
                )
                reject(lambda: preview(db))
                reject(lambda: apply(db))
                assert counts(db) == (0, 0)
                test.rollback()
        stage(db, first, first, apply=True, operator=operator)
        reject(lambda: preview(db))
        reject(lambda: apply(db))
        assert counts(db) == (1, 1)
        db.rollback()
    with target.begin() as db:
        db.execute(
            text("ALTER TABLE domains.audit ADD CHECK (details->>'status' <> 'failed')")
        )
        try:
            apply(db)
        except IntegrityError as error:
            assert error.orig.sqlstate == "23514" and counts(db) == (0, 0)
        else:
            raise AssertionError(
                "Second creator audit failure left a partial inventory"
            )
        db.rollback()
    with target.begin() as db:
        assert apply(db) == dict(source=3, matched=0, inserted=3)
        db.rollback()
    with target.begin() as db:
        assert counts(db) == (0, 0)
    gate = Barrier(2)

    def race(_):
        with target.begin() as db:
            gate.wait(timeout=15)
            return apply(db)["inserted"]

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(race, range(2))) == [0, 3]
    pg("pg_dump", "-Fc", "-f", "multi.dump", "multi_target")
    pg("pg_restore", "-e", "-1", "-d", "multi_restored", "multi.dump")
    for engine in (target, restored):
        with engine.begin() as db:
            assert preview(db) == apply(db) == dict(source=3, matched=3, inserted=0)
            assert counts(db) == (3, 3)
            assert dict(
                db.execute(
                    select(m.DomainOrder.id, m.DomainOrder.created_by_user_id)
                ).all()
            ) == {order.key: order.creator for order in batch.orders}
            assert all(
                not active and not rights
                for active, rights in db.execute(
                    select(accounts.c.active, accounts.c.permissions)
                )
            )
            row = db.execute(
                select(m.Audit.__table__).where(m.Audit.resource == second.key)
            ).one()
            assert row.action == HISTORY_ACTION and row.actor == operator
            assert (
                row.details["membership"] == str(dns.membership)
                and row.details["role"] == dns.role
            )
            for drift in [
                dict(actor=uuid4()),
                dict(action=ACTION),
                dict(details={**row.details, "role": "tenant_admin"}),
            ]:
                with db.begin_nested() as test:
                    db.execute(
                        m.Audit.__table__.update()
                        .where(m.Audit.resource == second.key)
                        .values(**drift)
                    )
                    reject(lambda: preview(db))
                    reject(lambda: apply(db))
                    test.rollback()
            with db.begin_nested() as test:
                db.execute(
                    m.DomainOrder.__table__.delete().where(
                        m.DomainOrder.id == second.key
                    )
                )
                db.execute(
                    m.Audit.__table__.delete().where(m.Audit.resource == second.key)
                )
                reject(lambda: preview(db))
                reject(lambda: apply(db))
                assert counts(db) == (2, 2)
                test.rollback()
            assert preview(db)["matched"] == 3
        engine.dispose()
    roster_case(fresh, pg, source, approved)
    source.dispose()
    print(
        "Three closed registrations for two creators passed role, rollback, race and restore checks"
    )


def roster_case(fresh, pg, source, approved):
    from sqlalchemy import select, text
    from ithute_domains import storage as m
    from ithute_shared.login import initialize, lifecycle, organisations
    from ithute_shared.login.storage import accounts
    from ithute_shared.security import initialize as controls
    from . import member_seed, organisation_seed
    from .domain_order_seed import stage_rostered_history
    from .test_customer_profile_seed import reject

    first = approved.orders[0]
    tenant = first.tenant
    roster = member_seed.RosterV1(
        "domains",
        tenant,
        first.company,
        approved.approved_at,
        approved.captured,
        approved.operator,
        tuple(
            member_seed.MemberV1(
                c.membership, c.creator, c.role, c.user_created, c.joined
            )
            for c in sorted(approved.creators, key=lambda c: c.membership)
        ),
    )
    with source.begin() as db:
        db.execute(
            text(
                "ALTER TABLE public.users ADD COLUMN is_platform_owner boolean NOT NULL DEFAULT false"
            )
        )
    target = fresh("rostered_domains")
    initialize(target, "domains")
    organisations.initialize(target, "domains")
    lifecycle.initialize(target, "domains")
    controls(target, "domains")
    m.initialize(target)

    def apply(db, review=roster):
        return stage_rostered_history(
            db, source, approved, review, apply=True, operator=approved.operator
        )

    with target.begin() as db:
        organisation_seed.stage(
            db, organisation_seed.snapshot(source, "domains", [tenant]), apply=True
        )
        db.execute(m.Account.__table__.insert().values(tenant_id=tenant))
        reject(lambda: apply(db))
        assert db.scalar(select(accounts.c.id)) is None
        result = member_seed.stage(
            db, source, roster, apply=True, operator=approved.operator
        )
        assert result["inserted"] == 2
        reject(lambda: apply(db, replace(roster, operator=uuid4())))
        assert stage_rostered_history(db, source, approved, roster)["inserted"] == 0

    # A changed mapping can still have the same tenant, subject and empty grants.
    # Require the original membership ID and receipt before accepting any order.
    with target.begin() as db:
        db.execute(
            accounts.update()
            .where(accounts.c.subject == str(first.creator))
            .values(id=uuid4().hex)
        )
        reject(lambda: apply(db))
        assert db.scalar(select(m.DomainOrder.id)) is None
        db.rollback()
    with source.begin() as db:
        db.execute(
            text("UPDATE public.users SET is_platform_owner=true WHERE id=:u"),
            dict(u=first.creator),
        )
    with target.begin() as db:
        reject(lambda: apply(db))
        assert db.scalar(select(m.DomainOrder.id)) is None
    with source.begin() as db:
        db.execute(
            text("UPDATE public.users SET is_platform_owner=false WHERE id=:u"),
            dict(u=first.creator),
        )
    with target.begin() as db:
        assert apply(db)["inserted"] == 3
        db.rollback()
    with target.begin() as db:
        assert apply(db)["inserted"] == 3
    pg("pg_dump", "-Fc", "-f", "rostered.dump", "rostered_domains")
    restored = fresh("rostered_copy")
    pg("pg_restore", "-e", "-1", "-d", "rostered_copy", "rostered.dump")
    with restored.begin() as db:
        assert apply(db) == dict(source=3, matched=3, inserted=0)
        assert dict(
            db.execute(select(m.DomainOrder.id, m.DomainOrder.created_by_user_id)).all()
        ) == {order.key: order.creator for order in approved.orders}
    target.dispose()
    restored.dispose()
    cancellation_case(fresh,pg,source,approved,roster)
    print(
        "Reviewed directory and three closed orders passed changed owner, source drift, rollback and restored replay"
    )


def cancellation_case(fresh, pg, source, approved, roster):
    import json
    from datetime import timedelta
    from sqlalchemy import select, text, func
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.orm import Session
    from fastapi import HTTPException
    from ithute_domains.service import RegistrarReceipt, reconcile_order
    from ithute_domains import storage as m
    from ithute_shared.login import initialize, lifecycle, organisations
    from ithute_shared.security import initialize as controls
    from . import member_seed, organisation_seed
    from .domain_order_seed import snapshot_history
    from .domain_cancellation_seed import (
        CanceledHistoryV3,
        CancellationV3,
        stage_cancellations,
        _verify,
    )
    from .test_customer_profile_seed import reject

    first, second, third = approved.orders
    delta = timedelta(seconds=1)
    roster = replace(roster, captured=roster.captured + 3 * delta)
    attempts = tuple(
        CancellationV3(o, uuid4(), uuid4(), o.created + delta, o.created + 2 * delta)
        for o in (first, replace(second, domain=first.domain, status="canceled"), third)
    )
    history = CanceledHistoryV3(roster, attempts)
    with source.begin() as db:
        db.execute(
            text(
                """CREATE TABLE public.audit_logs(
            id uuid PRIMARY KEY,tenant_id uuid,actor_user_id uuid,action text,
            resource_type text,resource_id text,metadata_json text,created_at timestamptz)"""
            )
        )
        for entry in attempts:
            o = entry.order
            db.execute(
                text("""UPDATE public.domain_orders SET domain_name=:name,
                status='canceled',response_json=:response WHERE id=:key"""),
                dict(
                    name=o.domain,
                    key=o.key,
                    response=json.dumps(
                        {
                            "message": "Canceled by customer",
                            "canceled_at": entry.canceled.isoformat(),
                        }
                    ),
                ),
            )
            db.execute(
                text("""INSERT INTO public.audit_logs VALUES
                (:a,:t,:u,'domain.order.create','domain_order',:k,:data,:created),
                (:b,:t,:u,'domain.order.cancel','domain_order',:k,'{}',:cancel)"""),
                dict(
                    a=entry.creation_event,
                    b=entry.cancel_event,
                    k=str(o.key),
                    t=o.tenant,
                    u=o.creator,
                    data=json.dumps(
                        {"operation": "register", "domain": o.domain, "years": o.years},
                        sort_keys=True,
                    ),
                    created=o.created,
                    cancel=entry.cancel_transaction,
                ),
            )
    # A v2 review must continue to reject repeated attempts and nonempty replies.
    reject(lambda: snapshot_history(source, approved))
    reject(
        lambda: replace(approved, orders=tuple(e.order for e in attempts)).validate()
    )
    target = fresh("canceled_orders")
    initialize(target, "domains")
    organisations.initialize(target, "domains")
    lifecycle.initialize(target, "domains")
    controls(target, "domains")
    m.initialize(target)

    def apply(db, review=history):
        return stage_cancellations(
            db, source, review, apply=True, operator=roster.operator
        )

    def counts(db):
        return tuple(
            db.scalar(select(func.count()).select_from(model))
            for model in (m.DomainOrder, m.Audit)
        )

    a, b, c = attempts
    with target.begin() as db:
        organisation_seed.stage(
            db,
            organisation_seed.snapshot(source, "domains", [first.tenant]),
            apply=True,
        )
        db.execute(m.Account.__table__.insert().values(tenant_id=first.tenant))
        reject(lambda: apply(db))
        member_seed.stage(db, source, roster, apply=True, operator=roster.operator)
        assert stage_cancellations(db, source, history) == dict(
            source=3, matched=0, inserted=0
        )
        reject(
            lambda: stage_cancellations(
                db, source, history, apply=True, operator=first.creator
            )
        )
        for invalid in (
            (a, b),
            (b, a, c),
            (a, b, b),
            (a, replace(b, cancel_event=a.creation_event), c),
            (replace(a, canceled=b.order.created), b, c),
            (replace(a, cancel_transaction=first.created), b, c),
            (a, replace(b, canceled=roster.captured + delta), c),
            (a, replace(b, order=replace(b.order, membership=first.membership)), c),
            (a, b, replace(c, order=replace(c.order, status="failed"))),
        ):
            reject(lambda: apply(db, replace(history, attempts=invalid)))
        assert counts(db) == (0, 0)
    for sql in (
        "UPDATE domain_orders SET status='pending' WHERE id=:key",
        "UPDATE domain_orders SET provider_order_id='unresolved' WHERE id=:key",
        "UPDATE domain_orders SET response_json='{}' WHERE id=:key",
        "UPDATE audit_logs SET metadata_json='{}' WHERE id=:creation",
        "UPDATE audit_logs SET actor_user_id=:other WHERE id=:cancel",
        "UPDATE audit_logs SET tenant_id=:other WHERE id=:cancel",
        "UPDATE audit_logs SET created_at=created_at+interval '1 second' WHERE id=:cancel",
        "DELETE FROM audit_logs WHERE id=:creation",
        """INSERT INTO audit_logs SELECT :other,:other,actor_user_id,action,
           resource_type,upper(resource_id),metadata_json,created_at FROM audit_logs WHERE id=:cancel""",
    ):
        with source.begin() as db:
            params = dict(
                key=second.key,
                other=first.creator,
                cancel=b.cancel_event,
                creation=b.creation_event,
            )
            assert db.execute(text(sql), params).rowcount == 1
            reject(lambda: _verify(db, history))
            db.rollback()
    with source.begin() as db:
        db.execute(
            text("CREATE TABLE receipt_dependency (id uuid REFERENCES audit_logs(id))")
        )
        reject(lambda: _verify(db, history))
        db.rollback()
    with target.begin() as db:
        db.execute(
            m.Domain.__table__.insert().values(
                tenant_id=first.tenant,
                ascii_name=first.domain,
                unicode_name=first.domain,
                verification_token_hash="0" * 64,
                verification_token_hint="fixture",
                verification_record_name="_verify." + first.domain,
                created_by_user_id=first.creator,
            )
        )
        reject(lambda: apply(db))
        assert counts(db) == (0, 0)
        db.rollback()
    with target.begin() as db:
        db.execute(
            text(
                "ALTER TABLE domains.audit ADD CHECK (action <> 'seed.domain.cancel.v3')"
            )
        )
        try:
            apply(db)
        except IntegrityError:
            assert counts(db) == (0, 0)
        else:
            raise AssertionError("Partial receipt inventory accepted")
        db.rollback()
    with target.begin() as db:
        assert apply(db)["inserted"] == 3
        db.rollback()
    start = Barrier(2)

    def race(_):
        with target.begin() as db:
            start.wait(timeout=10)
            return apply(db)["inserted"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(race, range(2))) == [0, 3]
    pg("pg_dump", "-Fc", "-f", "canceled.dump", "canceled_orders")
    restored = fresh("canceled_copy")
    pg("pg_restore", "-1", "-e", "-d", "canceled_copy", "canceled.dump")
    # The older attempt and the retry are both terminal. A delayed simulated
    # receipt must never turn either into a fulfilled registration.
    for entry in (a, b):
        order = entry.order
        receipt = RegistrarReceipt(
            order.tenant,
            order.key,
            order.domain,
            "register",
            order.years,
            "fixture",
            "delayed",
            "completed",
        )
        with Session(restored) as session:
            try:
                reconcile_order(
                    session, order.tenant, SimpleNamespace(id=roster.operator), receipt
                )
            except HTTPException as exc:
                assert exc.status_code == 409
            else:
                raise AssertionError("Canceled attempt accepted late fulfillment")
    with restored.begin() as db:
        assert apply(db) == dict(source=3, matched=3, inserted=0)
        assert counts(db) == (3, 6)
        assert set(db.scalars(select(m.Audit.id))) == {
            k for e in attempts for k in (e.creation_event, e.cancel_event)
        }
        assert (
            db.scalar(
                select(m.DomainOrder.id).where(m.DomainOrder.response_json.is_not(None))
            )
            is None
        )
        assert set(
            db.scalars(
                select(m.DomainOrder.created_by_user_id).where(
                    m.DomainOrder.domain_name == first.domain
                )
            )
        ) == {first.creator, second.creator}
        db.execute(
            m.Audit.__table__.update()
            .where(m.Audit.id == b.cancel_event)
            .values(actor=first.creator)
        )
        reject(lambda: apply(db))
        db.rollback()
    with restored.begin() as db:
        db.execute(m.Audit.__table__.delete().where(m.Audit.id == a.cancel_event))
        reject(lambda: apply(db))
        assert counts(db) == (3, 5)
        db.rollback()
    with restored.begin() as db:
        db.execute(
            m.DomainOrder.__table__.update()
            .where(m.DomainOrder.id == a.order.key)
            .values(tenant_id=uuid4())
        )
        reject(lambda: apply(db))
        db.rollback()
    with source.begin() as db:
        db.execute(
            text("UPDATE audit_logs SET actor_user_id=:actor WHERE id=:cancel"),
            dict(actor=second.creator, cancel=c.cancel_event),
        )
    with restored.begin() as db:
        reject(lambda: apply(db))
        assert counts(db) == (3, 6)
    target.dispose()
    restored.dispose()
    print(
        "Domains v3 passed three cancellations, two attempts on one name, six receipts, late fulfillment denial, conflict, rollback, race and restored replay"
    )


if __name__ == "__main__":
    run()
