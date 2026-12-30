"""Run explicitly with python -m scripts.independence.test_billing_plan_seed."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4


def run():
    from .test_organisation_seed import check_product_pin

    if not __debug__:
        raise RuntimeError("Assertions required")
    from sqlalchemy import func, inspect, select, text
    from sqlalchemy.exc import IntegrityError
    from ithute_billing.catalog import DEFAULT_PLANS
    from ithute_billing.database import initialize as billing
    from ithute_billing.models import Base
    from ithute_billing.service import Billing
    from ithute_shared.login import initialize
    from .billing_plan_seed import FIELDS, SOURCE, TARGET, CatalogV1, snapshot, stage
    from .rehearse import disposable
    from .test_customer_profile_seed import reject

    with disposable() as (fresh, pg):
        source, target, restored, wrong = [
            fresh("plans_" + name) for name in ("source", "target", "restore", "wrong")
        ]
        with source.begin() as db:
            # Frozen host BillingPlan v1 shape, independent of the target metadata.
            db.execute(text("""CREATE TABLE public.billing_plans(
                id uuid PRIMARY KEY,
                code varchar(50) NOT NULL UNIQUE,
                name varchar(120) NOT NULL,
                currency varchar(3) NOT NULL,
                monthly_price_minor integer NOT NULL,
                annual_price_minor integer,
                setup_fee_minor integer NOT NULL,
                included_mailboxes integer NOT NULL,
                included_domains integer NOT NULL,
                included_storage_mb integer NOT NULL,
                max_api_keys integer NOT NULL,
                allow_metered_overages boolean NOT NULL,
                overage_mailbox_minor integer NOT NULL,
                overage_domain_minor integer NOT NULL,
                overage_storage_gb_minor integer NOT NULL,
                overage_api_key_minor integer NOT NULL,
                overage_hosted_project_minor integer NOT NULL,
                overage_hosting_storage_gb_minor integer NOT NULL,
                overage_database_minor integer NOT NULL,
                overage_database_storage_gb_minor integer NOT NULL,
                overage_source_storage_gb_minor integer NOT NULL,
                included_hosted_projects integer NOT NULL,
                hosting_storage_mb integer NOT NULL,
                hosting_memory_mb_per_project integer NOT NULL,
                hosting_cpu_millicores_per_project integer NOT NULL,
                hosting_pids_per_project integer NOT NULL,
                hosting_database_limit integer NOT NULL,
                hosting_database_storage_mb integer NOT NULL,
                hosting_source_storage_mb integer NOT NULL,
                product_category varchar(80) NOT NULL,
                description varchar(500) NOT NULL,
                website_pages integer NOT NULL,
                includes_website_design boolean NOT NULL,
                includes_logo_design boolean NOT NULL,
                includes_brand_guide boolean NOT NULL,
                includes_company_profile boolean NOT NULL,
                includes_letterhead boolean NOT NULL,
                includes_page_headers_footers boolean NOT NULL,
                includes_business_templates boolean NOT NULL,
                included_revisions integer NOT NULL,
                content_updates_per_month integer NOT NULL,
                support_level varchar(40) NOT NULL,
                minimum_term_months integer NOT NULL,
                price_from boolean NOT NULL,
                customer_visible boolean NOT NULL,
                featured boolean NOT NULL,
                sort_order integer NOT NULL,
                is_active boolean NOT NULL,
                lifecycle_state varchar(24) NOT NULL,
                retired_at timestamptz,
                created_at timestamptz NOT NULL DEFAULT now(),
                updated_at timestamptz NOT NULL DEFAULT now()
            )"""))
            for plan in DEFAULT_PLANS:
                db.execute(
                    SOURCE.insert().values(
                        **plan,
                        id=uuid4(),
                        lifecycle_state="legacy",
                        customer_visible=False,
                    )
                )
            scope = [
                tuple(r)
                for r in db.execute(
                    select(SOURCE.c.id, SOURCE.c.code).order_by(SOURCE.c.code).limit(2)
                )
            ]
        assert len(scope) == 2 and len(DEFAULT_PLANS) > 2
        first, second = scope
        for invalid in (
            [],
            [first, first],
            [first, (first[0], second[1])],
            [first, (second[0], first[1])],
            [(uuid4(), first[1])],
            [(first[0], second[1])],
            [(first[0], "effective-unknown")],
        ):
            reject(lambda: snapshot(source, invalid))
        batch = snapshot(source, scope)
        assert len(batch.rows) == 2 and len(FIELDS) == 52
        approval = batch.approval()
        assert snapshot(source, reversed(scope)).approval() == approval
        assert first[1] not in repr(batch)

        with source.connect() as db, db.begin():
            db.execute(
                SOURCE.update()
                .where(SOURCE.c.id == first[0])
                .values(customer_visible=True)
            )
        reject(lambda: snapshot(source, scope))
        with source.begin() as db:
            db.execute(
                SOURCE.update()
                .where(SOURCE.c.id == first[0])
                .values(customer_visible=False)
            )
        # Re-read the source after changing its update time. Prior approval must fail.
        with source.begin() as db:
            db.execute(
                SOURCE.update()
                .where(SOURCE.c.id == first[0])
                .values(
                    monthly_price_minor=SOURCE.c.monthly_price_minor + 1,
                )
            )
        changed = snapshot(source, scope)
        assert changed.approval() != approval
        # Recreate the frozen, reviewed synthetic input before any apply.
        frozen = next(
            dict(zip(FIELDS, row, strict=True))
            for row in batch.rows
            if row[0] == first[0]
        )
        with source.begin() as db:
            db.execute(SOURCE.update().where(SOURCE.c.id == first[0]).values(frozen))
        assert snapshot(source, scope) == batch
        initialize(target, "billing")
        initialize(wrong, "hardware")
        billing(target)
        with wrong.begin() as db:
            reject(lambda: stage(db, batch, approval, apply=True))
        with target.connect() as db:
            reject(lambda: stage(db, batch, approval, apply=True))
            with db.begin():
                reject(lambda: stage(db, changed, approval, apply=True))
                reject(lambda: stage(db, batch, approval, apply="yes"))
                reject(lambda: stage(db, CatalogV1(batch.rows * 2), approval))
                assert stage(db, batch, approval) == {
                    "matched": 0,
                    "missing": 2,
                    "inserted": 0,
                }
                assert db.scalar(select(func.count()).select_from(TARGET)) == 0
                assert stage(db, batch, approval, apply=True)["inserted"] == 2
                check_product_pin(target)
                db.rollback()
        expected = dict(zip(FIELDS, batch.rows[0], strict=True))
        stale = target.execution_options(isolation_level="REPEATABLE READ")
        alias = dict(expected, id=uuid4(), code=" " + expected["code"].upper())
        with stale.begin() as db:
            assert db.scalar(select(func.count()).select_from(TARGET)) == 0
            with target.begin() as other:
                other.execute(TARGET.insert().values(alias))
            reject(lambda: stage(db, batch, approval, apply=True))
            reject(lambda: stage(db, batch, approval))
        with target.begin() as db:
            assert db.scalar(select(func.count()).select_from(TARGET)) == 1
            db.execute(TARGET.delete().where(TARGET.c.id == alias["id"]))
        with target.execution_options(isolation_level="AUTOCOMMIT").begin() as db:
            reject(lambda: stage(db, batch, approval, apply=True))
        unlocked = source.execution_options(isolation_level="AUTOCOMMIT")
        reject(lambda: snapshot(unlocked, scope))
        for change in (
            {"id": uuid4()},
            {"code": "different"},
            {"id": uuid4(), "code": "\t" + expected["code"].upper() + "\n"},
            {"included_mailboxes": 99999},
        ):
            with target.begin() as db:
                db.execute(TARGET.insert().values({**expected, **change}))
                reject(lambda: stage(db, batch, approval, apply=True))
                assert db.scalar(select(func.count()).select_from(TARGET)) == 1
                db.rollback()
        with target.begin() as db:
            db.execute(
                text("ALTER TABLE billing.billing_plans ADD COLUMN unexpected boolean")
            )
            reject(lambda: stage(db, batch, approval, apply=True))
            db.rollback()
        with target.begin() as db:
            db.execute(
                text(
                    "ALTER TABLE billing.billing_plans ALTER COLUMN setup_fee_minor TYPE bigint"
                )
            )
            reject(lambda: stage(db, batch, approval, apply=True))
            db.rollback()
        with target.begin() as db:
            db.execute(text("ALTER TABLE billing.billing_plans ADD CHECK (false)"))
            try:
                stage(db, batch, approval, apply=True)
            except IntegrityError:
                assert db.scalar(select(func.count()).select_from(TARGET)) == 0
            else:
                raise AssertionError("Constraint failure expected")
            db.rollback()

        with target.begin() as db:
            db.execute(
                text(
                    "ALTER TABLE billing.billing_plans ALTER COLUMN updated_at DROP NOT NULL"
                )
            )
            reject(lambda: stage(db, batch, approval, apply=True))
            db.rollback()

        # A partial index cannot protect every legacy code. Column types alone
        # do not establish ownership of a plan ID or uniqueness of its code.
        with target.begin() as db:
            ix = next(
                index["name"]
                for index in inspect(db).get_indexes("billing_plans", schema="billing")
                if index["unique"] and index["column_names"] == ["code"]
            )
            quoted = db.dialect.identifier_preparer.quote_identifier(ix)
            db.execute(text(f"DROP INDEX billing.{quoted}"))
            db.execute(
                text(
                    "CREATE UNIQUE INDEX visible_only ON billing.billing_plans(code)"
                    " WHERE customer_visible"
                )
            )
            reject(lambda: stage(db, batch, approval))
            reject(lambda: stage(db, batch, approval, apply=True))
            assert db.scalar(select(func.count()).select_from(TARGET)) == 0
            db.rollback()
        for statement in (
            "ALTER TABLE billing.billing_plans ENABLE ROW LEVEL SECURITY",
            "CREATE RULE ignore_plan AS ON INSERT TO billing.billing_plans DO INSTEAD NOTHING",
            "CREATE TRIGGER changed BEFORE UPDATE ON billing.billing_plans "
            "FOR EACH ROW EXECUTE FUNCTION suppress_redundant_updates_trigger()",
        ):
            with target.begin() as db:
                db.execute(text(statement))
                reject(lambda: stage(db, batch, approval))
                reject(lambda: stage(db, batch, approval, apply=True))
                assert db.scalar(select(func.count()).select_from(TARGET)) == 0
                db.rollback()
        with source.begin() as db:
            db.execute(
                text(
                    "ALTER TABLE public.billing_plans DROP CONSTRAINT billing_plans_pkey"
                )
            )
        reject(lambda: snapshot(source, scope))
        with source.begin() as db:
            db.execute(text("ALTER TABLE public.billing_plans ADD PRIMARY KEY (id)"))
        assert snapshot(source, scope) == batch

        gate = Barrier(2)

        def import_plans(_):
            with target.begin() as db:
                gate.wait(timeout=15)
                return stage(db, batch, approval, apply=True)["inserted"]

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(import_plans, range(2))) == [0, 2]

        def verify(engine):
            with engine.begin() as db:
                assert stage(db, batch, approval, apply=True) == {
                    "matched": 2,
                    "missing": 0,
                    "inserted": 0,
                }
                assert (
                    tuple(
                        tuple(r)
                        for r in db.execute(select(TARGET).order_by(TARGET.c.id))
                    )
                    == batch.rows
                )
                assert not db.execute(Billing(None).public_plan_query()).all()
                for table in Base.metadata.tables.values():
                    if table is not TARGET:
                        assert db.scalar(select(func.count()).select_from(table)) == 0
                reject(lambda: stage(db, changed, changed.approval(), apply=True))

        verify(target)
        pg("pg_dump", "-Fc", "-f", "catalog.dump", "plans_target")
        pg(
            "pg_restore",
            "--single-transaction",
            "--exit-on-error",
            "-d",
            "plans_restore",
            "catalog.dump",
        )
        verify(restored)
        assert snapshot(source, scope) == batch
        for engine in (source, target, restored, wrong):
            engine.dispose()
    print(
        "Billing legacy v1 passed 2 x 52 fields, approval, rollback, conflicts, race and restore"
    )


if __name__ == "__main__":
    run()
