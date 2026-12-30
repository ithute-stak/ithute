"""Explicit disposable test. Run python -m scripts.independence.test_canceled_subscription_seed."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import uuid4


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from sqlalchemy import func, select, text
    from sqlalchemy.orm import Session
    from ithute_billing.catalog import DEFAULT_PLANS
    from ithute_billing.database import initialize as billing
    from ithute_billing.service import Billing
    from ithute_shared.login import initialize
    from ithute_shared.login.organisations import initialize as registry, organisations
    from . import billing_plan_seed as plans, organisation_seed as directory
    from .canceled_subscription_seed import ClosedV1, TARGET, stage
    from .rehearse import disposable
    from .test_customer_profile_seed import reject

    with disposable() as (fresh, pg):
        source, target, restored = [
            fresh("closed_" + key) for key in ("source", "target", "restore")
        ]
        tenant, plan, subscription = uuid4(), uuid4(), uuid4()
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)
        end = start + timedelta(days=30)
        name = "Closed fixture"
        item = DEFAULT_PLANS[0]
        with source.begin() as db:
            plans.SOURCE.create(db)
            db.execute(
                plans.SOURCE.insert().values(
                    **item,
                    id=plan,
                    lifecycle_state="legacy",
                    customer_visible=False,
                    created_at=start,
                    updated_at=start
                )
            )
            db.execute(
                text(
                    """CREATE TABLE public.tenants(
                id uuid PRIMARY KEY,name text,status text,approved_at timestamptz,rejected_at timestamptz)"""
                )
            )
            db.execute(
                text(
                    "INSERT INTO public.tenants VALUES (:id,:name,'suspended',:start,NULL)"
                ),
                dict(id=tenant, name=name, start=start),
            )
            db.execute(
                text(
                    "CREATE TYPE subscriptionstatus AS ENUM ('trialing','active','past_due','canceled')"
                )
            )
            db.execute(text("""CREATE TABLE public.tenant_subscriptions(
                id uuid PRIMARY KEY,tenant_id uuid NOT NULL UNIQUE REFERENCES tenants(id) ON DELETE CASCADE,
                plan_id uuid NOT NULL REFERENCES billing_plans(id),
                base_plan_id uuid REFERENCES billing_plans(id) ON DELETE RESTRICT,
                pending_plan_id uuid REFERENCES billing_plans(id) ON DELETE RESTRICT,
                pending_plan_effective_at timestamptz,status subscriptionstatus NOT NULL,
                current_period_start timestamptz NOT NULL,current_period_end timestamptz NOT NULL,
                cancel_at_period_end boolean NOT NULL,provider varchar(40) NOT NULL,
                provider_customer_id varchar(120),provider_subscription_id varchar(120),
                past_due_since timestamptz,grace_ends_at timestamptz,
                created_at timestamptz NOT NULL,updated_at timestamptz NOT NULL)"""))
            db.execute(
                text(
                    """INSERT INTO public.tenant_subscriptions
                (id,tenant_id,plan_id,status,current_period_start,current_period_end,
                 cancel_at_period_end,provider,created_at,updated_at)
                VALUES (:id,:tenant,:plan,'canceled',:start,:end,false,'manual',:start,:end)"""
                ),
                dict(id=subscription, tenant=tenant, plan=plan, start=start, end=end),
            )
            db.execute(
                text(
                    """CREATE TABLE public.billing_invoices(
                id uuid PRIMARY KEY,tenant_id uuid NOT NULL REFERENCES tenants,
                subscription_id uuid REFERENCES tenant_subscriptions ON DELETE SET NULL)"""
                )
            )
            db.execute(
                text(
                    "CREATE TABLE public.usage_snapshots(id uuid PRIMARY KEY, tenant_id uuid REFERENCES tenants)"
                )
            )
            db.execute(
                text(
                    "CREATE TABLE public.billing_payment_events(id uuid PRIMARY KEY, tenant_id uuid REFERENCES tenants)"
                )
            )

        catalog = plans.snapshot(source, [(plan, item["code"])])
        org = directory.snapshot(source, "billing", [tenant])
        approved = ClosedV1(
            subscription,
            tenant,
            name,
            plan,
            item["code"],
            catalog.approval(),
            start,
            end,
            start,
            end,
            end + timedelta(days=1),
        )
        assert name not in repr(approved)
        initialize(target, "billing")
        registry(target, "billing")
        billing(target)
        count = select(func.count()).select_from(TARGET)

        def challenge(db, evidence=approved):
            for apply in (False, True):
                reject(lambda: stage(db, source, evidence, apply=apply))

        with target.begin() as db:
            challenge(db)
            directory.stage(db, org, apply=True)
            challenge(db)
            plans.stage(db, catalog, catalog.approval(), apply=True)
            assert db.scalar(count) == 0
        # A frozen target must never mask another writer activating the organisation.
        stale = target.execution_options(isolation_level="REPEATABLE READ")
        with stale.begin() as db:
            assert db.scalar(select(organisations.c.active)) is False
            with target.begin() as other:
                other.execute(organisations.update().values(active=True))
            challenge(db)
        with target.begin() as db:
            db.execute(organisations.update().values(active=False))
        with target.execution_options(isolation_level="AUTOCOMMIT").begin() as db:
            challenge(db)
        unlocked = source.execution_options(isolation_level="AUTOCOMMIT")
        with target.begin() as db:
            reject(lambda: stage(db, unlocked, approved, apply=True))

        with target.begin() as db:
            for change in (
                dict(subscription=uuid4()),
                dict(tenant=uuid4()),
                dict(organisation="Other"),
                dict(plan=uuid4()),
                dict(plan_digest="0" * 64),
                dict(captured=start),
                dict(end=end - timedelta(days=1)),
                dict(updated=start),
            ):
                challenge(db, replace(approved, **change))
            db.execute(text("SET LOCAL lock_timeout = '2s'"))
            assert stage(db, source, approved) == dict(matched=0, source=1, inserted=0)
            assert db.scalar(count) == 0
            assert db.scalar(text("SHOW lock_timeout")) == "2s"
            assert stage(db, source, approved, apply=True)["inserted"] == 1
            assert db.scalar(text("SHOW lock_timeout")) == "2s"
            db.rollback()
        with target.begin() as db:
            assert db.scalar(count) == 0

        def challenge_source():
            for mutation, undo in (
                (
                    "ALTER TABLE billing_invoices ALTER COLUMN tenant_id DROP NOT NULL; "
                    "INSERT INTO billing_invoices(id) VALUES(gen_random_uuid())",
                    "DELETE FROM billing_invoices; "
                    "ALTER TABLE billing_invoices ALTER COLUMN tenant_id SET NOT NULL",
                ),
                (
                    "INSERT INTO usage_snapshots VALUES(gen_random_uuid(),NULL)",
                    "DELETE FROM usage_snapshots",
                ),
                (
                    "UPDATE tenants SET approved_at=(SELECT current_period_end FROM tenant_subscriptions)",
                    "UPDATE tenants SET approved_at=(SELECT created_at FROM tenant_subscriptions)",
                ),
                (
                    "UPDATE tenant_subscriptions SET status='active'",
                    "UPDATE tenant_subscriptions SET status='canceled'",
                ),
                (
                    "UPDATE tenant_subscriptions SET cancel_at_period_end=true",
                    "UPDATE tenant_subscriptions SET cancel_at_period_end=false",
                ),
                (
                    "UPDATE tenant_subscriptions SET provider_customer_id='fixture'",
                    "UPDATE tenant_subscriptions SET provider_customer_id=NULL",
                ),
                (
                    "UPDATE tenant_subscriptions SET base_plan_id=plan_id",
                    "UPDATE tenant_subscriptions SET base_plan_id=NULL",
                ),
                (
                    "UPDATE tenants SET rejected_at=now()",
                    "UPDATE tenants SET rejected_at=NULL",
                ),
                (
                    "INSERT INTO billing_invoices SELECT gen_random_uuid(),tenant_id,id FROM tenant_subscriptions",
                    "DELETE FROM billing_invoices",
                ),
                (
                    "INSERT INTO usage_snapshots SELECT gen_random_uuid(),id FROM tenants",
                    "DELETE FROM usage_snapshots",
                ),
                (
                    "INSERT INTO billing_payment_events VALUES(gen_random_uuid(),NULL)",
                    "DELETE FROM billing_payment_events",
                ),
            ):
                with source.begin() as db:
                    db.execute(text(mutation))
                with target.begin() as db:
                    challenge(db)
                with source.begin() as db:
                    db.execute(text(undo))

        # A failure after the physical insert must roll back only the savepoint.
        from unittest.mock import patch
        from . import canceled_subscription_seed as closed

        original_check = closed._present

        def fail_after_insert(db, expected, *, origin):
            matched = original_check(db, expected, origin=origin)
            if not origin and matched:
                raise ValueError("Synthetic reconciliation failure")
            return matched

        with target.begin() as db:
            with patch.object(closed, "_present", fail_after_insert):
                reject(lambda: stage(db, source, approved, apply=True))
            assert db.scalar(count) == 0
        challenge_source()
        gate = Barrier(2)

        def race(_):
            with target.begin() as db:
                gate.wait(timeout=10)
                return stage(db, source, approved, apply=True)["inserted"]

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(race, range(2))) == [0, 1]
        challenge_source()
        pg("pg_dump", "-Fc", "-f", "closed.dump", "closed_target")
        pg("pg_restore", "-1", "-e", "-d", "closed_restore", "closed.dump")
        for engine in (target, restored):
            with engine.begin() as db:
                assert stage(db, source, approved, apply=True) == dict(
                    source=1, inserted=0, matched=1
                )
                assert (
                    db.scalar(count) == 1
                    and db.scalar(select(organisations.c.active)) is False
                )
                assert (
                    dict(db.execute(select(TARGET)).mappings().one())
                    == approved.values()
                )
            with Session(engine) as db:
                service = Billing(lambda *_: {})
                decision = service.entitlement_decision(db, tenant, "mailbox")
                assert (
                    not decision["allowed"]
                    and decision["reason"] == "Subscription is canceled"
                )
                assert service.get_subscription(db, uuid4()) is None
            for statement in (
                organisations.update().values(active=True),
                TARGET.update().values(status="active"),
                TARGET.update().values(tenant_id=uuid4()),
                TARGET.update().values(id=uuid4()),
                plans.TARGET.update().values(monthly_price_minor=1),
                text(
                    "ALTER TABLE billing.tenant_subscriptions DROP CONSTRAINT uq_tenant_subscription_tenant"
                ),
                text(
                    "ALTER TABLE billing.tenant_subscriptions DROP CONSTRAINT tenant_subscriptions_plan_id_fkey"
                ),
                text("ALTER TABLE billing.billing_invoices ENABLE ROW LEVEL SECURITY"),
                text(
                    "CREATE TABLE billing.other_history (link uuid REFERENCES billing.tenant_subscriptions)"
                ),
                text(
                    "ALTER TABLE billing.billing_invoices DROP CONSTRAINT billing_invoices_subscription_id_fkey"
                ),
                text("ALTER TYPE billing.subscriptionstatus ADD VALUE 'unknown'"),
            ):
                with engine.begin() as db:
                    db.execute(statement)
                    challenge(db)
                    db.rollback()
        for engine in (source, target, restored):
            engine.dispose()
    print(
        "Closed subscription v1 passed dependency checks, rollback, concurrency, replay, restore and entitlement denial"
    )


if __name__ == "__main__":
    run()
