"""Run explicitly with python -m scripts.independence.test_customer_profile_seed."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import tomllib
from uuid import UUID, uuid4


def reject(call):
    try:
        call()
    except ValueError:
        return
    raise AssertionError("Expected rejection")


def check_visibility(source, target, capture, preview, apply):
    """A concurrent activation must invalidate even a pre-existing preview."""
    from sqlalchemy import select
    from ithute_shared.login.organisations import organisations

    stale = target.execution_options(isolation_level="REPEATABLE READ")
    with stale.begin() as db:
        before = list(db.scalars(select(organisations.c.active)))
        assert before and not any(before)
        with target.begin() as writer:
            writer.execute(organisations.update().values(active=True))
        reject(lambda: preview(db))
        reject(lambda: apply(db))
    with target.begin() as db:
        assert all(db.scalars(select(organisations.c.active)))
        reject(lambda: preview(db))
        reject(lambda: apply(db))
        db.execute(organisations.update().values(active=False))
    with target.execution_options(isolation_level="AUTOCOMMIT").begin() as db:
        reject(lambda: preview(db))
        reject(lambda: apply(db))
    reject(lambda: capture(source.execution_options(isolation_level="AUTOCOMMIT")))


def check_provenance(db, audit, preview, apply, *, blocked_actor=None):
    """Neither a dry run nor a retry may silently accept missing evidence."""
    from sqlalchemy import select

    row = dict(db.execute(select(audit).limit(1)).mappings().one())
    duplicate = dict(row, id=uuid4())
    for drift in (
        audit.delete().where(audit.c.id == row["id"]),
        audit.insert().values(**duplicate),
        audit.update().values(actor_user_id=UUID(int=0)),
        audit.update().values(resource_type="different"),
        audit.update().values(action="different"),
    ):
        with db.begin_nested() as simulated:
            db.execute(drift)
            reject(preview)
            reject(apply)
            simulated.rollback()
    if blocked_actor:
        with db.begin_nested() as simulated:
            db.execute(audit.update().values(actor_user_id=blocked_actor))
            reject(preview)
            reject(apply)
            simulated.rollback()


def run():
    from .test_organisation_seed import check_product_pin

    if not __debug__:
        raise RuntimeError("Assertions required")
    from sqlalchemy import select, text
    from ithute_shared.login import initialize
    from ithute_shared.login.organisations import initialize as registry, organisations
    from ithute_customer_operations.storage import (
        initialize as schema,
        Account,
        AuditLog,
        CustomerProfile,
    )
    from .rehearse import disposable
    from .customer_profile_seed import snapshot, stage
    from .organisation_seed import snapshot as org_snapshot, stage as org_stage

    root = Path(__file__).resolve().parents[2]
    catalog = tomllib.loads((root / "products/catalog.toml").read_text())["products"]
    product = "customer_operations"
    assert product in catalog and len(catalog) == 14
    operator = uuid4()
    pairs = [(uuid4(), uuid4()) for _ in range(3)]
    selected = pairs[:2]
    with disposable() as (fresh, run_pg):
        source = fresh("source_profiles")
        target = fresh("target_profiles")
        other = fresh("other_profiles")
        restored = fresh("recovered_profiles")
        with source.begin() as db:
            db.execute(text("""CREATE TABLE public.tenants(
                id uuid PRIMARY KEY, name text, status text, approved_at timestamptz,
                rejected_at timestamptz)"""))
            db.execute(text("""CREATE TABLE public.customer_profiles(
                id uuid PRIMARY KEY, tenant_id uuid UNIQUE REFERENCES public.tenants,
                billing_email varchar(320), phone varchar(60), address_line1 varchar(200),
                address_line2 varchar(200), city varchar(120), country varchar(120) NOT NULL,
                company_registration_number varchar(120), tax_number varchar(120),
                created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL,
                unrelated text)"""))
            for i, (tenant, key) in enumerate(pairs):
                db.execute(
                    text(
                        "INSERT INTO public.tenants VALUES (:id,:name,'active',now(),NULL)"
                    ),
                    dict(id=tenant, name=f"Fixture {i}"),
                )
                db.execute(
                    text("""INSERT INTO public.customer_profiles VALUES (
                    :key,:tenant,:email,NULL,'Sample',NULL,'Test city','Lesotho',
                    'sample',:tax,now()-interval '1 day',now(),'excluded')"""),
                    dict(
                        key=key,
                        tenant=tenant,
                        email=f"fixture{i}@example.invalid",
                        tax=f"000{i}",
                    ),
                )
        reject(lambda: snapshot(source, selected + selected))
        reject(lambda: snapshot(source, [(pairs[0][0], pairs[1][1])]))
        reject(lambda: snapshot(source, selected + [(uuid4(), uuid4())]))
        # A privileged reader can still see rows with RLS enabled. Refuse the
        # filtered schema even when these particular fixture rows are visible.
        with source.begin() as db:
            db.execute(
                text("ALTER TABLE public.customer_profiles ENABLE ROW LEVEL SECURITY")
            )
        reject(lambda: snapshot(source, selected))
        with source.begin() as db:
            db.execute(
                text("ALTER TABLE public.customer_profiles DISABLE ROW LEVEL SECURITY")
            )
            db.execute(
                text(
                    "ALTER TABLE public.customer_profiles DROP CONSTRAINT customer_profiles_tenant_id_key"
                )
            )
        reject(lambda: snapshot(source, selected))
        with source.begin() as db:
            db.execute(
                text("ALTER TABLE public.customer_profiles ADD UNIQUE (tenant_id)")
            )
        batch = snapshot(source, selected)
        assert len(batch.rows) == 2 and "fixture" not in repr(batch) + repr(batch.rows)
        assert all(not hasattr(p, "unrelated") for p in batch.rows)
        initialize(other, "billing")
        with other.begin() as db:
            reject(lambda: stage(db, batch, selected, apply=True, operator=operator))
        initialize(target, product)
        registry(target, product)
        schema(target)
        orgs = org_snapshot(source, product, [p[0] for p in selected])
        audit = AuditLog.__table__
        profiles = CustomerProfile.__table__
        with target.begin() as db:
            reject(lambda: stage(db, batch, selected))
            org_stage(db, orgs, apply=True)
            reject(lambda: stage(db, batch, selected))
            db.execute(
                Account.__table__.insert(), [{"tenant_id": t} for t, _ in selected]
            )
        check_visibility(
            source,
            target,
            lambda engine: snapshot(engine, selected),
            lambda db: stage(db, batch, selected),
            lambda db: stage(db, batch, selected, apply=True, operator=operator),
        )
        with target.connect() as db:
            tx = db.begin()
            reject(lambda: stage(db, batch, selected, apply=True, operator=UUID(int=0)))
            with db.begin_nested() as orphan:
                db.execute(
                    audit.insert().values(
                        tenant_id=selected[0][0],
                        actor_user_id=operator,
                        action="profile.seed.v1",
                        resource_type="customer_profile",
                        resource_id=str(selected[0][1]),
                    )
                )
                reject(lambda: stage(db, batch, selected))
                reject(
                    lambda: stage(db, batch, selected, apply=True, operator=operator)
                )
                orphan.rollback()
            for change in (
                "ALTER TABLE customer_operations.audit ENABLE ROW LEVEL SECURITY",
                "CREATE TABLE public.unmapped (profile uuid REFERENCES customer_operations.customer_profiles(id))",
                "ALTER TABLE product_login.accounts DROP CONSTRAINT accounts_tenant_subject_key",
            ):
                with db.begin_nested() as fault:
                    db.execute(text(change))
                    reject(lambda: stage(db, batch, selected))
                    reject(
                        lambda: stage(
                            db, batch, selected, apply=True, operator=operator
                        )
                    )
                    assert not db.execute(select(profiles)).all()
                    assert not db.execute(select(audit)).all()
                    fault.rollback()
            reject(lambda: stage(db, batch, selected, apply=True))
            reject(lambda: stage(db, batch, selected[::-1][:1]))
            reject(lambda: stage(db, batch, selected, apply="yes", operator=operator))
            assert stage(db, batch, selected) == dict(
                source=2, matching=0, missing=2, inserted=0
            )
            assert not db.execute(select(profiles)).all()
            assert (
                stage(db, batch, selected, apply=True, operator=operator)["inserted"]
                == 2
            )
            check_product_pin(target)
            tx.rollback()
            assert not db.execute(select(profiles)).all()
            assert not db.execute(select(audit)).all()

        def attempt(_):
            with target.begin() as db:
                return stage(db, batch, selected, apply=True, operator=operator)[
                    "inserted"
                ]

        with ThreadPoolExecutor(2) as workers:
            assert sorted(workers.map(attempt, range(2))) == [0, 2]
        with target.connect() as db, db.begin() as tx:
            first, second = batch.rows
            for altered in (
                replace(first, tax_number="different"),
                replace(first, country=""),
                replace(first, phone="x" * 61),
                replace(first, updated_at=first.created_at.replace(tzinfo=None)),
            ):
                reject(
                    lambda: stage(
                        db,
                        replace(batch, rows=(altered, second)),
                        selected,
                        apply=True,
                        operator=operator,
                    )
                )
            swapped = replace(
                batch, rows=(replace(first, id=second.id), replace(second, id=first.id))
            )
            reject(lambda: stage(db, swapped, selected, apply=True, operator=operator))
            wrong = [(r.tenant_id, r.id) for r in swapped.rows]
            reject(lambda: stage(db, swapped, wrong, apply=True, operator=operator))
            db.execute(organisations.update().values(active=True))
            reject(lambda: stage(db, batch, selected, apply=True, operator=operator))
            tx.rollback()

        def verify(engine):
            with engine.begin() as db:
                reject(lambda: stage(db, batch, selected, apply=True, operator=uuid4()))
                check_provenance(
                    db,
                    audit,
                    lambda: stage(db, batch, selected),
                    lambda: stage(db, batch, selected, apply=True, operator=operator),
                )
                assert (
                    stage(db, batch, selected, apply=True, operator=operator)[
                        "matching"
                    ]
                    == 2
                )
                # Both rows still exist, but only one receipt changed.
                with db.begin_nested() as drift:
                    key = db.scalar(select(audit.c.id).order_by(audit.c.id).limit(1))
                    db.execute(
                        audit.update()
                        .where(audit.c.id == key)
                        .values(actor_user_id=uuid4())
                    )
                    reject(
                        lambda: stage(
                            db, batch, selected, apply=True, operator=operator
                        )
                    )
                    drift.rollback()
                rows = db.execute(select(profiles)).all()
                assert {(p.tenant_id, p.id) for p in rows} == set(selected)
                assert {p.tax_number for p in rows} == {"0000", "0001"}
                assert all(p.phone is None for p in rows)
                events = db.execute(select(audit)).all()
                assert len(events) == 2
                assert {(e.tenant_id, e.resource_id) for e in events} == {
                    (t, str(k)) for t, k in selected
                }
                assert all(
                    e.actor_user_id == operator and e.action == "profile.seed.v1"
                    for e in events
                )
                assert not any(db.scalars(select(organisations.c.active)))

        verify(target)
        run_pg("pg_dump", "-Fc", "-f", "profiles.dump", "target_profiles")
        run_pg(
            "pg_restore",
            "--exit-on-error",
            "--single-transaction",
            "-d",
            "recovered_profiles",
            "profiles.dump",
        )
        verify(restored)
        assert snapshot(source, selected) == batch
        for engine in (source, target, other, restored):
            engine.dispose()
    print(
        "Customer Operations profile v1 passed scope, conflicts, rollback, concurrent replay and restore"
    )


if __name__ == "__main__":
    run()
