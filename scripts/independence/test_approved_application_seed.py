"""Exercise approval reconciliation only on synthetic, disposable snapshots."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import uuid4


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from sqlalchemy import event, text
    from ithute_billing.catalog import DEFAULT_PLANS
    from . import approved_application_seed as seed, billing_plan_seed as plans
    from .application_seed import PendingV1, snapshot as pending
    from .rehearse import disposable, snapshot
    from .test_customer_profile_seed import reject

    created = datetime(2026, 1, 2, tzinfo=timezone.utc)
    transaction = created + timedelta(days=1)
    approval = transaction + timedelta(seconds=1)
    start = approval + timedelta(seconds=1)
    end = start + timedelta(days=14)
    decision = start + timedelta(seconds=1)
    request = PendingV1(
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
        "Synthetic approval",
        "reviewed-plan",
        created,
    )
    plan = uuid4()
    with disposable() as (fresh, pg):
        source, restored = fresh("trial_source"), fresh("trial_restore")
        with source.begin() as db:
            plans.SOURCE.create(db)
            db.execute(text("""
            CREATE TABLE users(id uuid PRIMARY KEY,is_active boolean,is_platform_owner boolean,created_at timestamptz);
            CREATE TABLE tenants(id uuid PRIMARY KEY,name text,status text,created_at timestamptz,
                requested_plan_code text,requires_approval boolean,approved_at timestamptz,
                approved_by_user_id uuid REFERENCES users ON DELETE SET NULL,rejected_at timestamptz,rejection_reason text);
            CREATE TABLE tenant_memberships(id uuid PRIMARY KEY,tenant_id uuid REFERENCES tenants,
                user_id uuid REFERENCES users,role text,status text,created_at timestamptz,UNIQUE(tenant_id,user_id));
            CREATE TABLE customer_profiles(id uuid PRIMARY KEY,tenant_id uuid UNIQUE REFERENCES tenants,
                billing_email text,phone text,address_line1 text,address_line2 text,city text,country text,
                company_registration_number text,tax_number text,created_at timestamptz,updated_at timestamptz);
            CREATE TABLE audit_logs(id uuid PRIMARY KEY,tenant_id uuid,actor_user_id uuid,
                action text,resource_type text,resource_id text,created_at timestamptz,metadata_json text);
            CREATE TYPE subscriptionstatus AS ENUM ('trialing','active','past_due','canceled');
            CREATE TABLE public.tenant_subscriptions(
                id uuid PRIMARY KEY,tenant_id uuid NOT NULL UNIQUE REFERENCES tenants(id) ON DELETE CASCADE,
                plan_id uuid NOT NULL REFERENCES billing_plans(id),
                base_plan_id uuid REFERENCES billing_plans(id) ON DELETE RESTRICT,
                pending_plan_id uuid REFERENCES billing_plans(id) ON DELETE RESTRICT,
                pending_plan_effective_at timestamptz,status subscriptionstatus NOT NULL,
                current_period_start timestamptz NOT NULL,current_period_end timestamptz NOT NULL,
                cancel_at_period_end boolean NOT NULL,provider varchar(40) NOT NULL,
                provider_customer_id varchar(120),provider_subscription_id varchar(120),
                past_due_since timestamptz,grace_ends_at timestamptz,
                created_at timestamptz NOT NULL,updated_at timestamptz NOT NULL);
            CREATE TABLE public.billing_invoices(
                id uuid PRIMARY KEY,tenant_id uuid NOT NULL REFERENCES tenants,
                subscription_id uuid REFERENCES tenant_subscriptions ON DELETE SET NULL);
            CREATE TABLE public.usage_snapshots(id uuid PRIMARY KEY, tenant_id uuid REFERENCES tenants);
            CREATE TABLE public.billing_payment_events(id uuid PRIMARY KEY, tenant_id uuid REFERENCES tenants);
            """))
            # Synthetic sellable plan with limits from the repository reference data.
            item = dict(
                DEFAULT_PLANS[0],
                code=request.plan,
                id=plan,
                lifecycle_state="sellable",
                is_active=True,
                customer_visible=True,
                created_at=created,
                updated_at=created,
            )
            plan_row = tuple(
                db.execute(
                    plans.SOURCE.insert().values(**item).returning(*plans.SOURCE.c)
                ).one()
            )
            e = seed.ApprovalV1(
                request,
                uuid4(),
                uuid4(),
                uuid4(),
                transaction,
                approval,
                start,
                end,
                14,
                uuid4(),
                decision,
                decision + timedelta(hours=1),
                plan_row,
            )
            params = dict(
                **vars(request),
                **vars(e),
                plan_id=plan,
                resource=str(request.tenant),
                other=uuid4()
            )
            for sql in (
                "INSERT INTO users VALUES(:applicant,true,false,:created),(:reviewer,true,true,:created)",
                "INSERT INTO tenants VALUES(:tenant,:company,'active',:created,:plan,false,:approved_at,:reviewer,NULL,NULL)",
                "INSERT INTO tenant_memberships VALUES(:membership,:tenant,:applicant,'tenant_admin','active',:created)",
                "INSERT INTO customer_profiles(id,tenant_id,created_at,updated_at) VALUES(:profile,:tenant,:created,:created)",
                """INSERT INTO audit_logs VALUES
                   (:submission,:tenant,:applicant,'customer.application.create','tenant',:resource,:created,NULL),
                   (:decision,:tenant,:reviewer,'customer.application.approve','tenant',:resource,:event_at,NULL)""",
                """INSERT INTO tenant_subscriptions(id,tenant_id,plan_id,status,current_period_start,current_period_end,
                   cancel_at_period_end,provider,created_at,updated_at)
                   VALUES(:subscription,:tenant,:plan_id,'trialing',:start,:end,false,'manual',:subscription_created,:subscription_created)""",
            ):
                db.execute(text(sql), params)

        assert request.company not in repr(e) and request.plan not in repr(e)
        expected = dict(applications=1, events=2, plans=1, subscriptions=1)
        original = snapshot(source)
        reject(lambda: pending(source, request))
        reject(
            lambda: seed.reconcile(
                source.execution_options(isolation_level="AUTOCOMMIT"), e
            )
        )
        for drift in (
            replace(e, request=replace(request, profile=uuid4())),
            replace(e, request=replace(request, tenant=uuid4())),
            replace(e, request=replace(request, membership=uuid4())),
            replace(e, reviewer=request.applicant),
            replace(e, reviewer=uuid4()),
            replace(e, event_at=e.event_at + timedelta(seconds=2)),
            replace(e, decision=e.submission),
            replace(e, subscription=uuid4()),
            replace(e, event_at=transaction),
            replace(e, cutoff=end),
            replace(e, approved_at=approval.replace(tzinfo=None)),
            replace(e, period_days=True),
            replace(e, period_days=13),
            replace(e, end=end + timedelta(microseconds=1)),
            replace(e, plan_row=plan_row[:-1]),
            replace(
                e,
                plan_row=tuple(
                    False if field == "monthly_price_minor" else value
                    for field, value in zip(plans.FIELDS, plan_row, strict=True)
                ),
            ),
        ):
            reject(lambda: seed.reconcile(source, drift))
        with ThreadPoolExecutor(max_workers=4) as pool:
            assert (
                list(pool.map(lambda _: seed.reconcile(source, e), range(8)))
                == [expected] * 8
            )
        assert snapshot(source) == original
        pg("pg_dump", "-Fc", "-f", "approval.dump", "trial_source")
        pg("pg_restore", "-1", "-e", "-d", "trial_restore", "approval.dump")
        assert (
            snapshot(restored) == original and seed.reconcile(restored, e) == expected
        )

        # Each mutation is confined to this disposable copy. Restore the exact
        # fixture after each challenge, including the two-transaction crash gap.
        challenges = (
            (
                "UPDATE tenants SET approved_by_user_id=:applicant",
                "UPDATE tenants SET approved_by_user_id=:reviewer",
            ),
            (
                "UPDATE tenant_memberships SET status='inactive'",
                "UPDATE tenant_memberships SET status='active'",
            ),
            (
                "UPDATE audit_logs SET metadata_json='{}' WHERE id=:decision",
                "UPDATE audit_logs SET metadata_json=NULL WHERE id=:decision",
            ),
            (
                "UPDATE tenant_subscriptions SET pending_plan_id=:plan_id",
                "UPDATE tenant_subscriptions SET pending_plan_id=NULL",
            ),
            (
                "UPDATE tenant_subscriptions SET current_period_end=current_period_end + interval '1 day'",
                "UPDATE tenant_subscriptions SET current_period_end=:end",
            ),
            (
                "DELETE FROM audit_logs WHERE id=:decision",
                """INSERT INTO audit_logs VALUES(:decision,:tenant,:reviewer,'customer.application.approve',
                'tenant',:resource,:event_at,NULL)""",
            ),
            (
                "UPDATE audit_logs SET actor_user_id=:applicant WHERE id=:decision",
                "UPDATE audit_logs SET actor_user_id=:reviewer WHERE id=:decision",
            ),
            (
                "UPDATE audit_logs SET tenant_id=:other WHERE id=:submission",
                "UPDATE audit_logs SET tenant_id=:tenant WHERE id=:submission",
            ),
            (
                "INSERT INTO audit_logs SELECT :other,tenant_id,actor_user_id,action,resource_type,resource_id,created_at,NULL FROM audit_logs WHERE id=:decision",
                "DELETE FROM audit_logs WHERE id=:other",
            ),
            (
                "UPDATE tenants SET requires_approval=true",
                "UPDATE tenants SET requires_approval=false",
            ),
            (
                "UPDATE users SET is_platform_owner=false WHERE id=:reviewer",
                "UPDATE users SET is_platform_owner=true WHERE id=:reviewer",
            ),
            (
                "INSERT INTO tenant_memberships VALUES(:other,:tenant,:reviewer,'staff','inactive',:created)",
                "DELETE FROM tenant_memberships WHERE id=:other",
            ),
            (
                "UPDATE billing_plans SET monthly_price_minor=monthly_price_minor+1",
                "UPDATE billing_plans SET monthly_price_minor=monthly_price_minor-1",
            ),
            (
                "UPDATE tenant_subscriptions SET status='active'",
                "UPDATE tenant_subscriptions SET status='trialing'",
            ),
            (
                "UPDATE tenant_subscriptions SET provider_customer_id='synthetic'",
                "UPDATE tenant_subscriptions SET provider_customer_id=NULL",
            ),
            (
                "UPDATE tenant_subscriptions SET updated_at=:event_at",
                "UPDATE tenant_subscriptions SET updated_at=:subscription_created",
            ),
            (
                "UPDATE tenant_subscriptions SET current_period_end=:cutoff",
                "UPDATE tenant_subscriptions SET current_period_end=:end",
            ),
            (
                "INSERT INTO billing_invoices VALUES(:other,:tenant,:subscription)",
                "DELETE FROM billing_invoices WHERE id=:other",
            ),
            (
                "INSERT INTO usage_snapshots VALUES(:other,:tenant)",
                "DELETE FROM usage_snapshots WHERE id=:other",
            ),
            (
                "INSERT INTO billing_payment_events VALUES(:other,:tenant)",
                "DELETE FROM billing_payment_events WHERE id=:other",
            ),
            (
                "ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY",
                "ALTER TABLE audit_logs DISABLE ROW LEVEL SECURITY",
            ),
            (
                "ALTER TABLE tenant_subscriptions ENABLE ROW LEVEL SECURITY",
                "ALTER TABLE tenant_subscriptions DISABLE ROW LEVEL SECURITY",
            ),
        )

        def mutate(sql):
            with restored.begin() as db:
                db.execute(text(sql), params)

        for change, undo in challenges:
            mutate(change)
            reject(lambda: seed.reconcile(restored, e))
            mutate(undo)
            assert seed.reconcile(restored, e) == expected
        assert snapshot(restored) == original

        # Require both the precise approved duration and the exact original end.
        mutate(
            "UPDATE tenant_subscriptions SET current_period_end=current_period_end + interval '3 days'"
        )
        different = replace(e, end=end + timedelta(days=3), period_days=17)
        assert seed.reconcile(restored, different) == expected
        reject(lambda: seed.reconcile(restored, e))
        mutate("UPDATE tenant_subscriptions SET current_period_end=:end")
        reject(lambda: seed.reconcile(restored, different))
        with restored.begin() as db:
            db.execute(
                plans.SOURCE.insert().values(
                    **dict(item, id=uuid4(), code=request.plan.upper())
                )
            )
        reject(lambda: seed.reconcile(restored, e))
        with restored.begin() as db:
            db.execute(
                plans.SOURCE.delete().where(plans.SOURCE.c.code == request.plan.upper())
            )
        assert snapshot(restored) == original

        # A concurrent revision cannot split a single repeatable-read capture.
        changed = []

        def drift_after_events(conn, cursor, sql, *_):
            if "FROM public.audit_logs WHERE id=" in sql and not changed:
                changed.append(True)
                mutate("UPDATE tenant_subscriptions SET cancel_at_period_end=true")

        event.listen(restored, "after_cursor_execute", drift_after_events)
        try:
            assert seed.reconcile(restored, e) == expected and changed
        finally:
            event.remove(restored, "after_cursor_execute", drift_after_events)
        reject(lambda: seed.reconcile(restored, e))
        assert snapshot(source) == original
        source.dispose()
        restored.dispose()
    print(
        "Approved application v1 passed read-only trial reconciliation, split commit, drift, concurrent replay and restore"
    )


if __name__ == "__main__":
    run()
