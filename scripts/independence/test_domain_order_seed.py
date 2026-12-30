"""Run explicitly using python -m scripts.independence.test_domain_order_seed."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from threading import Barrier
from types import SimpleNamespace
from uuid import uuid4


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


if __name__ == "__main__":
    run()
