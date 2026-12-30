"""Explicit disposable test. Run python -m scripts.independence.test_canceled_subscription_seed."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import uuid4


def exercise(*, paired, multiple=False):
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
    from .test_usage_history_seed import check_inactive_lock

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
            if paired:
                db.execute(text("""
                    CREATE TABLE public.usage_snapshots(
                        id uuid PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
                        mailboxes int NOT NULL,domains int NOT NULL,storage_bytes bigint NOT NULL,
                        api_keys int NOT NULL,hosted_projects int NOT NULL,hosting_storage_bytes bigint NOT NULL,
                        hosting_database_count int NOT NULL,hosting_database_storage_bytes bigint NOT NULL,
                        hosting_source_storage_bytes bigint NOT NULL,period_start timestamptz,
                        period_end timestamptz,captured_at timestamptz NOT NULL);
                    ALTER TABLE public.billing_invoices ADD COLUMN usage_snapshot_id uuid
                        REFERENCES public.usage_snapshots ON DELETE SET NULL;
                """))
            else:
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
        if paired:
            try:
                if multiple:
                    verify_series(source, target, restored, approved, pg)
                else:
                    verify_pair(source, target, restored, approved, pg)
            finally:
                for engine in (source, target, restored):
                    engine.dispose()
            return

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
            check_inactive_lock(target)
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
                text("ALTER TABLE product_login.organisations DROP CONSTRAINT organisations_pkey"),
                text("ALTER TABLE product_login.deployment DROP CONSTRAINT deployment_pkey"),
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


def verify_pair(source, target, restored, approved, pg):
    from unittest.mock import patch
    from sqlalchemy import select, text
    from sqlalchemy.orm import Session
    from ithute_billing.usage import Usage
    from ithute_billing.service import Billing
    from ithute_billing.database import provision_drafts, draft_history
    from ithute_shared.login.organisations import organisations
    from . import closed_usage_seed as combined, canceled_subscription_seed as sub
    from . import usage_history_seed as usage
    from .test_customer_profile_seed import reject
    from .test_usage_history_seed import check_inactive_lock
    from .rehearse import snapshot

    tenant = approved.tenant
    final = usage.PeriodV1(
        uuid4(),
        Usage(tenant, 7, 2, 2**35 + 3, 2, 3, 11, 4, 5, 9),
        approved.start,
        approved.end,
        approved.end + timedelta(minutes=5),
    )
    history = usage.HistoryV1(
        tenant, approved.organisation, approved.captured, (final,)
    )
    pair = combined.ClosedUsageV2(approved, history)
    assert approved.organisation not in repr(pair)

    def challenge(db, evidence=pair):
        for apply in (False, True):
            reject(lambda: combined.stage(db, source, evidence, apply=apply))

    with target.begin() as db:
        challenge(db)
    with source.begin() as db:
        db.execute(
            text("""INSERT INTO public.usage_snapshots VALUES
            (:id,:tenant,7,2,:allocated,2,3,11,4,5,9,:start,:end,:captured)"""),
            dict(
                id=final.id,
                tenant=tenant,
                allocated=2**35 + 3,
                start=final.start,
                end=final.end,
                captured=final.captured,
            ),
        )

    with source.begin() as db:
        db.execute(
            text(
                "INSERT INTO tenants VALUES(gen_random_uuid(),'unrelated','suspended',now(),NULL)"
            )
        )
    with target.begin() as db:
        assert combined.stage(db, source, pair) == dict(source=2, matched=0, inserted=0)
    provision_drafts(target)
    initial = snapshot(target)
    with target.begin() as db:
        # Neither v1 operation can independently approve a mixed history.
        for apply in (False, True):
            reject(lambda: sub.stage(db, source, approved, apply=apply))
            reject(lambda: usage.stage(db, source, history, apply=apply))
        assert combined.stage(db, source, pair) == dict(source=2, matched=0, inserted=0)
        for changed in (
            replace(history, tenant=uuid4()),
            replace(history, name="Another"),
            replace(history, cutoff=history.cutoff + timedelta(seconds=1)),
            replace(history, periods=(replace(final, id=uuid4()),)),
            replace(
                history,
                periods=(replace(final, start=final.start + timedelta(days=1)),),
            ),
            replace(
                history,
                periods=(replace(final, usage=replace(final.usage, mailboxes=8)),),
            ),
            replace(history, periods=(final, final)),
        ):
            challenge(db, replace(pair, history=changed))
        challenge(
            db, replace(pair, subscription=replace(approved, plan_digest="0" * 64))
        )
        reject(lambda: combined.stage(db, source, pair, apply=1))
        reject(lambda: combined.stage(db, target, pair, apply=True))
        assert combined.stage(db, source, pair, apply=True)["inserted"] == 2
        check_inactive_lock(target)
        db.rollback()
    assert snapshot(target) == initial

    for partial in (
        text("ALTER TABLE product_login.organisations DROP CONSTRAINT organisations_pkey"),
        sub.TARGET.insert().values(**approved.values()),
        usage.TABLE.insert().values(**history.rows()[final.id]),
        draft_history.insert().values(
            tenant_id=tenant, revision=1, actor="fixture", review="a" * 64
        ),
        text("ALTER TABLE billing.usage_snapshots ENABLE ROW LEVEL SECURITY"),
        text("ALTER TABLE billing.plan_draft_history_v1 ENABLE ROW LEVEL SECURITY"),
        organisations.update().values(active=True),
    ):
        with target.begin() as db:
            db.execute(partial)
            challenge(db)
            db.rollback()

    for sql in (
        "INSERT INTO billing_invoices(id,tenant_id,subscription_id) SELECT gen_random_uuid(),tenant_id,id FROM tenant_subscriptions",
        "INSERT INTO billing_invoices(id,tenant_id,usage_snapshot_id) SELECT gen_random_uuid(),tenant_id,id FROM usage_snapshots",
        "INSERT INTO billing_invoices(id,tenant_id,subscription_id) SELECT gen_random_uuid(),t.id,s.id FROM tenants t CROSS JOIN tenant_subscriptions s WHERE t.id<>s.tenant_id",
        "INSERT INTO billing_invoices(id,tenant_id,usage_snapshot_id) SELECT gen_random_uuid(),t.id,u.id FROM tenants t CROSS JOIN usage_snapshots u WHERE t.id<>u.tenant_id",
        "INSERT INTO billing_payment_events SELECT gen_random_uuid(),id FROM tenants",
        "INSERT INTO usage_snapshots SELECT gen_random_uuid(),tenant_id,mailboxes,domains,storage_bytes,api_keys,hosted_projects,hosting_storage_bytes,hosting_database_count,hosting_database_storage_bytes,hosting_source_storage_bytes,period_start,period_end,captured_at FROM usage_snapshots",
    ):
        with source.begin() as db:
            db.execute(text(sql))
        with target.begin() as db:
            challenge(db)
        with source.begin() as db:
            db.execute(
                text("DELETE FROM billing_invoices; DELETE FROM billing_payment_events")
            )
            db.execute(
                text("DELETE FROM usage_snapshots WHERE id<>:keep"), dict(keep=final.id)
            )

    with target.execution_options(isolation_level="REPEATABLE READ").begin() as stale:
        assert stale.scalar(select(organisations.c.active)) is False
        with target.begin() as db:
            db.execute(organisations.update().values(active=True))
        challenge(stale)
    with target.begin() as db:
        db.execute(organisations.update().values(active=False))
    with target.execution_options(isolation_level="AUTOCOMMIT").begin() as db:
        challenge(db)
    with target.begin() as db:
        reject(
            lambda: combined.stage(
                db,
                source.execution_options(isolation_level="AUTOCOMMIT"),
                pair,
                apply=True,
            )
        )

    # Fail on the second insert and verify the first also rolls back.
    from sqlalchemy.exc import IntegrityError

    with target.begin() as db:
        db.execute(
            text(
                "ALTER TABLE billing.usage_snapshots ADD CONSTRAINT fail_fixture CHECK(mailboxes=0)"
            )
        )
        try:
            combined.stage(db, source, pair, apply=True)
        except IntegrityError:
            pass
        else:
            raise AssertionError("Expected synthetic write failure")
        assert db.scalar(select(sub.TARGET.c.id)) is None
        assert db.scalar(select(usage.TABLE.c.id)) is None
        db.rollback()
    original = combined._present

    def fail_reconciliation(*args, **kwargs):
        ok = original(*args, **kwargs)
        if ok and not kwargs["source"]:
            raise ValueError("Synthetic second-read failure")
        return ok

    with target.begin() as db, patch.object(combined, "_present", fail_reconciliation):
        reject(lambda: combined.stage(db, source, pair, apply=True))
    assert snapshot(target) == initial

    gate = Barrier(2)

    def race(_):
        with target.begin() as db:
            gate.wait(timeout=15)
            return combined.stage(db, source, pair, apply=True)["inserted"]

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(race, range(2))) == [0, 2]
    pg("pg_dump", "-Fc", "-f", "paired.dump", "closed_target")
    pg("pg_restore", "-1", "-e", "-d", "closed_restore", "paired.dump")
    assert snapshot(restored) == snapshot(target)
    for engine in (target, restored):
        with engine.begin() as db:
            assert combined.stage(db, source, pair, apply=True) == dict(
                source=2, matched=2, inserted=0
            )
            assert (
                dict(db.execute(select(sub.TARGET)).mappings().one())
                == approved.values()
            )
            assert (
                dict(db.execute(select(usage.TABLE)).mappings().one())
                == history.rows()[final.id]
            )
            assert db.scalar(select(organisations.c.active)) is False
            db.execute(usage.TABLE.update().values(mailboxes=11))
            challenge(db)
            db.rollback()
        with Session(engine) as db:
            decision = Billing(lambda *_: {}).entitlement_decision(
                db, tenant, "mailbox"
            )
            assert (
                not decision["allowed"]
                and decision["reason"] == "Subscription is canceled"
            )
    print(
        "Closed usage v2 passed exact pairing, financial vetoes, atomic rollback, concurrency, restore and inactive access"
    )


def verify_series(source, target, restored, original, pg):
    from sqlalchemy import select, text
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.orm import Session
    from ithute_billing.service import Billing
    from ithute_billing.usage import Usage
    from ithute_shared.login.organisations import organisations
    from . import billing_plan_seed as plans, canceled_subscription_seed as sub
    from . import closed_usage_seed as combined, usage_history_seed as usage
    from .rehearse import snapshot
    from .test_customer_profile_seed import reject
    from .test_usage_history_seed import check_inactive_lock

    tenant = original.tenant
    span = original.end - original.start
    end = original.start + 3 * span
    approved = replace(
        original,
        start=end - span,
        end=end,
        updated=end,
        captured=end + timedelta(days=1),
    )
    periods = tuple(
        usage.PeriodV1(
            uuid4(),
            Usage(tenant, i + 1, 2, 2**35 + i, 2, 3, 11, 4, 5, 9),
            original.start + i * span,
            original.start + (i + 1) * span,
            original.start + (i + 1) * span + timedelta(minutes=5),
        )
        for i in range(3)
    )
    history = usage.HistoryV1(tenant, approved.organisation, approved.captured, periods)
    links = tuple((approved.subscription, p.id, approved.plan) for p in periods)
    series = combined.ClosedUsageV3(approved, history, links)
    assert approved.organisation not in repr(series)
    rows = history.rows()
    with source.begin() as db:
        db.execute(
            text("""UPDATE public.tenant_subscriptions SET current_period_start=:start,
                current_period_end=:end, updated_at=:end WHERE id=:id"""),
            dict(start=approved.start, end=end, id=approved.subscription),
        )
        db.execute(
            text(
                """INSERT INTO public.usage_snapshots VALUES
                (:id,:tenant_id,:mailboxes,:domains,:storage_bytes,:api_keys,:hosted_projects,
                 :hosting_storage_bytes,:hosting_database_count,:hosting_database_storage_bytes,
                 :hosting_source_storage_bytes,:period_start,:period_end,:captured_at)"""
            ),
            list(reversed(rows.values())),
        )

    def challenge(db, evidence=series):
        for apply in (False, True):
            reject(lambda: combined.stage(db, source, evidence, apply=apply))

    initial = snapshot(target)
    frozen = snapshot(source)
    first, middle, last = periods
    with target.begin() as db:
        assert combined.stage(db, source, series) == dict(
            source=4, matched=0, inserted=0
        )
        challenge(db, combined.ClosedUsageV2(approved, history))
        challenge(
            db, combined.ClosedUsageV2(approved, replace(history, periods=(last,)))
        )
        for changed in (
            links[:-1],
            links[::-1],
            (links[0], links[0], links[2]),
            ((uuid4(), first.id, approved.plan), *links[1:]),
            ((approved.subscription, first.id, uuid4()), *links[1:]),
        ):
            challenge(db, replace(series, links=changed))
        for changed in (
            replace(history, periods=(first, last)),
            replace(history, periods=(first, replace(middle, id=first.id), last)),
            replace(history, periods=(first, replace(middle, end=end), last)),
            replace(
                history,
                periods=(
                    first,
                    replace(middle, usage=replace(middle.usage, domains=8)),
                    last,
                ),
            ),
            replace(history, tenant=uuid4()),
        ):
            challenge(db, replace(series, history=changed))
        assert combined.stage(db, source, series, apply=True)["inserted"] == 4
        check_inactive_lock(target)
        db.rollback()
    assert snapshot(target) == initial

    # A re-approved digest cannot turn a later plan edit into historical terms.
    with source.begin() as db:
        db.execute(plans.SOURCE.update().values(updated_at=original.end))
    catalog = plans.snapshot(source, [(approved.plan, approved.code)])
    with target.begin() as db:
        db.execute(plans.TARGET.update().values(updated_at=original.end))
        changed = replace(approved, plan_digest=catalog.approval())
        challenge(db, replace(series, subscription=changed))
        db.rollback()
    with source.begin() as db:
        db.execute(plans.SOURCE.update().values(updated_at=original.start))
        db.execute(
            text(
                "INSERT INTO billing_invoices(id,tenant_id,usage_snapshot_id) VALUES(:id,:t,:u)"
            ),
            dict(id=uuid4(), t=tenant, u=middle.id),
        )
    with target.begin() as db:
        challenge(db)
    with source.begin() as db:
        db.execute(
            text("DELETE FROM billing_invoices WHERE usage_snapshot_id=:id"),
            dict(id=middle.id),
        )
    assert snapshot(source) == frozen
    with target.begin() as db:
        db.execute(sub.TARGET.insert().values(**approved.values()))
        db.execute(usage.TABLE.insert(), [rows[first.id], rows[last.id]])
        challenge(db)
        db.rollback()
    with target.begin() as db:
        db.execute(
            text("ALTER TABLE billing.usage_snapshots ADD CHECK (mailboxes < 3)")
        )
        try:
            combined.stage(db, source, series, apply=True)
        except IntegrityError:
            pass
        else:
            raise AssertionError("Failed final period was ignored")
        assert db.execute(select(sub.TARGET)).first() is None
        assert db.execute(select(usage.TABLE)).first() is None
        db.rollback()
    assert snapshot(target) == initial
    gate = Barrier(2)

    def stage(_):
        with target.begin() as db:
            gate.wait(timeout=15)
            return combined.stage(db, source, series, apply=True)["inserted"]

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(stage, range(2))) == [0, 4]
    pg("pg_dump", "-Fc", "-f", "series.dump", "closed_target")
    pg("pg_restore", "-1", "-e", "-d", "closed_restore", "series.dump")
    baseline = snapshot(target)
    for engine in (target, restored):
        with engine.begin() as db:
            assert combined.stage(db, source, series, apply=True) == dict(
                source=4, matched=4, inserted=0
            )
            assert (
                dict(db.execute(select(sub.TARGET)).mappings().one())
                == approved.values()
            )
            assert {
                r.id: dict(r) for r in db.execute(select(usage.TABLE)).mappings()
            } == rows
            assert db.scalar(select(organisations.c.active)) is False
        with Session(engine) as db:
            decision = Billing(lambda *_: {}).entitlement_decision(
                db, tenant, "mailbox"
            )
            assert (
                not decision["allowed"]
                and decision["reason"] == "Subscription is canceled"
            )
        assert snapshot(engine) == baseline
    assert snapshot(source) == frozen
    print(
        "Closed usage v3 passed three periods, explicit links, rollback, race, restore and denial"
    )


def run():
    exercise(paired=False)
    exercise(paired=True)
    exercise(paired=True, multiple=True)


if __name__ == "__main__":
    run()
