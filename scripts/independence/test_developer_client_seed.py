"""Use python -m scripts.independence.test_developer_client_seed in isolation."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from threading import Barrier
from uuid import uuid4


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from sqlalchemy import text, select, func
    from sqlalchemy.exc import IntegrityError
    from ithute_developer import storage as m
    from ithute_shared.login import initialize
    from ithute_shared.login.storage import accounts
    from ithute_shared.login.organisations import initialize as registry, organisations
    from .developer_client_seed import DisabledClientV1, snapshot, stage
    from .rehearse import disposable, snapshot as inventory
    from .test_customer_profile_seed import reject, check_provenance, check_visibility
    from .test_organisation_seed import check_product_pin

    key, tenant, owner, membership, actor, other = [uuid4() for _ in range(6)]
    created = datetime(2026, 12, 1, tzinfo=timezone.utc)
    approved = DisabledClientV1(
        key,
        tenant,
        "Fixture",
        owner,
        membership,
        "fixture-app",
        "Sample",
        "hosting",
        ("hosting.read",),
        created,
    )
    params = dict(k=key, t=tenant, u=owner, m=membership, other=other, d=created)
    with disposable() as (fresh, pg):
        source, target, restored = [
            fresh("client_" + name) for name in ("source", "target", "restored")
        ]

        def prepare(engine):
            with engine.begin() as db:
                for statement in [
                    """CREATE TABLE public.tenants(id uuid primary key, name text, status text,
                        approved_at timestamptz, rejected_at timestamptz, rejection_reason text)""",
                    """CREATE TABLE public.users(id uuid primary key, is_active boolean, created_at timestamptz)""",
                    """CREATE TABLE public.tenant_memberships(id uuid primary key, user_id uuid references public.users,
                        tenant_id uuid references public.tenants, status text, created_at timestamptz, unique(tenant_id,user_id))""",
                    """CREATE TABLE public.ithute_developer_clients(id uuid primary key,client_id varchar(160) unique,
                        name varchar(200),owner_ref varchar(255),allowed_products_json json,scopes_json json,
                        is_active boolean,metadata_json json,created_at timestamptz)""",
                    """CREATE TABLE public.ithute_webhook_subscriptions(id uuid primary key,
                        developer_client_id uuid references public.ithute_developer_clients on delete cascade)""",
                    "INSERT INTO public.tenants VALUES (:t,'Fixture','active',:d,NULL,NULL),(:other,'Other','active',:d,NULL,NULL)",
                    "INSERT INTO public.users VALUES (:u,true,:d)",
                    "INSERT INTO public.tenant_memberships VALUES (:m,:u,:t,'active',:d)",
                    """INSERT INTO public.ithute_developer_clients VALUES
                        (:k,'fixture-app','Sample',CAST(:u AS text),'["hosting"]','["hosting.read"]',false,'{}',:d)""",
                ]:
                    db.execute(text(statement), params)

        prepare(source)
        batch = snapshot(source, approved)
        assert batch == approved
        reject(lambda: snapshot(source, replace(approved, tenant=other)))
        reject(lambda: snapshot(source, replace(approved, product="other")))
        reject(
            lambda: snapshot(
                source, replace(approved, scopes=("hosting.read", "hosting.read"))
            )
        )
        reject(lambda: snapshot(source, replace(approved, scopes=("billing.read",))))
        reject(
            lambda: snapshot(
                source.execution_options(isolation_level="AUTOCOMMIT"), approved
            )
        )
        for n, statement in enumerate(
            (
                "UPDATE public.ithute_developer_clients SET is_active=true",
                "UPDATE public.ithute_developer_clients SET owner_ref='unmapped'",
                """UPDATE public.ithute_developer_clients SET allowed_products_json='["hosting","billing"]'""",
                """UPDATE public.ithute_developer_clients SET scopes_json='["hosting.write"]'""",
                """UPDATE public.ithute_developer_clients SET metadata_json='{"unexpected": true}'""",
                "UPDATE public.tenant_memberships SET status='inactive'",
                "UPDATE public.tenant_memberships SET created_at=created_at+interval '1 second'",
                "INSERT INTO public.ithute_developer_clients SELECT :other,' FIXTURE-APP ',name,owner_ref,allowed_products_json,scopes_json,is_active,metadata_json,created_at FROM public.ithute_developer_clients",
                "INSERT INTO public.tenant_memberships VALUES (:other,:u,:other,'active',:d)",
                "INSERT INTO public.ithute_webhook_subscriptions VALUES (:other,:k)",
                "ALTER TABLE public.ithute_webhook_subscriptions ENABLE ROW LEVEL SECURITY",
                "CREATE TABLE public.unknown (client uuid REFERENCES public.ithute_developer_clients)",
            )
        ):
            variant = fresh(f"source_variant_{n}")
            try:
                prepare(variant)
                with variant.begin() as db:
                    db.execute(text(statement), params)
                reject(lambda: snapshot(variant, approved))
            finally:
                variant.dispose()
        assert snapshot(source, approved) == batch
        initialize(target, "developer")
        registry(target, "developer")
        m.initialize(target)
        with target.begin() as db:
            db.execute(
                organisations.insert().values(
                    tenant=str(tenant), name="Fixture", active=False
                )
            )
            db.execute(
                accounts.insert().values(
                    id=uuid4().hex,
                    tenant=str(tenant),
                    subject=str(owner),
                    username="fixture",
                    permissions=[],
                    active=False,
                )
            )
            db.execute(m.Account.__table__.insert().values(tenant_id=tenant))

        exercise_owner(fresh, pg, prepare, approved, actor, other)

        def apply(db, operator=actor):
            return stage(db, batch, approved, apply=True, operator=operator)

        check_visibility(
            source,
            target,
            lambda store: snapshot(store, approved),
            lambda db: stage(db, batch, approved),
            apply,
        )
        with target.begin() as db:
            assert stage(db, batch, approved) == dict(source=1, matched=0, inserted=0)
            reject(lambda: apply(db, owner))
            assert apply(db)["inserted"] == 1
            check_product_pin(target)
            db.rollback()
        with target.begin() as db:
            db.execute(text("ALTER TABLE developer.audit ADD CHECK(false)"))
            try:
                apply(db)
            except IntegrityError:
                assert not db.execute(select(m.Client.id)).first()
                assert not db.execute(select(m.AuditLog.id)).first()
            else:
                raise AssertionError("Missing audit rollback")
            db.rollback()
        barrier = Barrier(2, timeout=15)

        def compete(_):
            with target.begin() as db:
                barrier.wait()
                return apply(db)["inserted"]

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(compete, range(2))) == [0, 1]
        for change in (
            text("UPDATE product_login.deployment SET product='foreign'"),
            accounts.update().values(active=True),
            organisations.update().values(active=True),
            accounts.update().values(permissions=["developer.read"]),
            m.Client.__table__.update().values(active=True),
            m.Client.__table__.update().values(scopes=["hosting.write"]),
            m.Client.__table__.update().values(owner_user_id=other),
            m.AuditLog.__table__.update().values(id=other),
            m.AuditLog.__table__.update().values(actor_user_id=owner),
            m.Request.__table__.insert().values(
                tenant_id=tenant,
                owner_user_id=owner,
                product="hosting",
                justification="Synthetic prior record",
                status="rejected",
            ),
            m.Client.__table__.insert().values(
                tenant_id=tenant,
                owner_user_id=owner,
                product="hosting",
                client_id=" FIXTURE-APP ",
                name="Another",
                scopes=["hosting.read"],
                active=False,
            ),
            m.AuditLog.__table__.update().values(action="client.create"),
            m.Subscription.__table__.insert().values(
                client=key,
                owner_user_id=owner,
                tenant_id=tenant,
                product="hosting",
                target="https://example.invalid",
                event="fixture",
                reference_id=other,
            ),
            text("ALTER TABLE developer.clients ENABLE ROW LEVEL SECURITY"),
        ):
            with target.begin() as db:
                db.execute(change)
                reject(lambda: stage(db, batch, approved))
                reject(lambda: apply(db))
                db.rollback()
        pg("pg_dump", "-Fc", "-f", "client.dump", "client_target")
        pg(
            "pg_restore",
            "--exit-on-error",
            "--single-transaction",
            "-d",
            "client_restored",
            "client.dump",
        )
        assert inventory(restored) == inventory(target)
        with restored.begin() as db:
            assert apply(db) == dict(source=1, matched=1, inserted=0)
            check_provenance(
                db,
                m.AuditLog.__table__,
                lambda: stage(db, batch, approved),
                lambda: apply(db),
                blocked_actor=owner,
            )
            reject(lambda: apply(db, other))
            substituted = replace(batch, membership=other)
            reject(
                lambda: stage(db, substituted, substituted, apply=True, operator=actor)
            )
            assert db.execute(select(m.Client.id, m.Client.active)).one() == (
                key,
                False,
            )
            for model in (m.Request, m.ApiKey, m.Subscription):
                assert not db.scalar(select(func.count()).select_from(model))
        for engine in source, target, restored:
            engine.dispose()
    print(
        "Disabled Developer client passed ownership, scope, dependencies, race, rollback and restore"
    )


def exercise_owner(fresh, pg, prepare, approved, actor, other):
    """Use the original empty target as a template for an independent restore."""
    from sqlalchemy import text, select, func
    from sqlalchemy.exc import IntegrityError
    from ithute_developer import storage as m
    from .developer_client_seed import snapshot_owner, stage_owner, stage
    from .rehearse import snapshot as inventory
    from .test_customer_profile_seed import reject, check_visibility

    owner, tenant = approved.owner, approved.tenant
    params = dict(k=approved.key, u=owner, other=other, d=approved.created)
    many, candidate, recovered = [
        fresh("portfolio_" + name) for name in ("source", "target", "restored")
    ]
    prepare(many)
    pg("pg_dump", "-Fc", "-f", "parents.dump", "client_target")
    pg("pg_restore", "-e", "-1", "-d", "portfolio_target", "parents.dump")
    second = replace(
        approved,
        key=uuid4(),
        client_id="second-app",
        name="Second",
        product="billing",
        scopes=("billing.read",),
    )
    review = tuple(sorted((approved, second), key=lambda item: item.key))
    with many.begin() as db:
        db.execute(
            text("""
            INSERT INTO public.ithute_developer_clients VALUES
                (:id,'second-app','Second',CAST(:u AS text),'["billing"]',
                 '["billing.read"]',false,'{}',:d)
        """),
            dict(params, id=second.key),
        )
    captured = snapshot_owner(many, review)
    assert captured == review
    for invalid in (
        (),
        (approved,),
        review[::-1],
        (approved, approved),
        (review[0], replace(review[1], client_id=review[0].client_id)),
        (review[0], replace(review[1], membership=other)),
        (review[0], replace(review[1], tenant=other)),
        (review[0], replace(review[1], owner=other)),
    ):
        reject(lambda: snapshot_owner(many, invalid))
        with candidate.begin() as db:
            reject(
                lambda: stage_owner(db, invalid, invalid, apply=True, operator=actor)
            )

    def update(*, active=False, ref=str(owner), name="Second"):
        with many.begin() as db:
            db.execute(
                text("""
                UPDATE public.ithute_developer_clients
                SET is_active=:active, owner_ref=:ref, name=:name
                WHERE id=:id
            """),
                dict(id=second.key, active=active, ref=ref, name=name),
            )

    for change in (
        dict(active=True),
        dict(ref=" " + str(owner)),
        dict(name="Different"),
    ):
        update(**change)
        reject(lambda: snapshot_owner(many, review))
    update()
    assert snapshot_owner(many, review) == captured

    def transfer(db, who=actor):
        return stage_owner(db, captured, review, apply=True, operator=who)

    preview = dict(source=2, matched=0, inserted=0)
    replay = dict(source=2, matched=2, inserted=0)
    check_visibility(
        many,
        candidate,
        lambda store: snapshot_owner(store, review),
        lambda db: stage_owner(db, captured, review),
        transfer,
    )
    with candidate.begin() as db:
        assert stage_owner(db, captured, review) == preview
        reject(lambda: transfer(db, owner))
        changed = (review[0], replace(review[1], name="Changed"))
        reject(lambda: stage_owner(db, changed, review, apply=True, operator=actor))
        assert transfer(db) == dict(preview, inserted=2)
        db.rollback()
    with candidate.begin() as db:
        # A failure on the second audit must also undo the first pair.
        db.execute(
            text(
                f"ALTER TABLE developer.audit ADD CHECK(resource_id <> '{review[1].key}')"
            )
        )
        try:
            transfer(db)
        except IntegrityError:
            assert not db.execute(select(m.Client.id)).first()
            assert not db.execute(select(m.AuditLog.id)).first()
        else:
            raise AssertionError("Partial portfolio accepted")
        db.rollback()
    with candidate.begin() as db:
        stage(db, approved, approved, apply=True, operator=actor)
        reject(lambda: transfer(db))
        reject(lambda: stage_owner(db, captured, review))
        assert list(db.scalars(select(m.Client.id))) == [approved.key]
        db.rollback()

    start = Barrier(2, timeout=15)

    def simultaneous(_):
        with candidate.begin() as db:
            start.wait()
            return transfer(db)["inserted"]

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(simultaneous, range(2))) == [0, 2]
    pg("pg_dump", "-Fc", "-f", "portfolio.dump", "portfolio_target")
    pg("pg_restore", "-e", "-1", "-d", "portfolio_restored", "portfolio.dump")
    assert inventory(candidate) == inventory(recovered)
    assert snapshot_owner(many, review) == captured
    with recovered.begin() as db:
        assert transfer(db) == replay
        assert stage_owner(db, captured, review) == replay
        reject(lambda: transfer(db, other))
        assert set(db.execute(select(m.Client.id, m.Client.active))) == {
            (item.key, False) for item in review
        }
        assert db.scalar(select(func.count()).select_from(m.AuditLog)) == 2
        for model in (m.Request, m.ApiKey, m.Subscription):
            assert not db.scalar(select(func.count()).select_from(model))
    assert inventory(candidate) == inventory(recovered)
    for change in (
        m.Request.__table__.insert().values(
            tenant_id=tenant,
            owner_user_id=owner,
            product="office",
            justification="Unreviewed",
            status="rejected",
        ),
        m.Client.__table__.insert().values(
            tenant_id=tenant,
            owner_user_id=owner,
            product="office",
            client_id="extra",
            name="Extra",
            scopes=["office.read"],
            active=False,
        ),
        m.Client.__table__.update()
        .where(m.Client.id == second.key)
        .values(active=True),
        m.AuditLog.__table__.update()
        .where(m.AuditLog.resource_id == str(second.key))
        .values(actor_user_id=other),
    ):
        with recovered.begin() as db:
            db.execute(change)
            reject(lambda: transfer(db))
            reject(lambda: stage_owner(db, captured, review))
            db.rollback()
    with many.begin() as db:
        db.execute(
            text("""
            INSERT INTO public.ithute_developer_clients
            SELECT :other,'omitted-app',name,owner_ref,allowed_products_json,
                   scopes_json,true,metadata_json,created_at
            FROM public.ithute_developer_clients WHERE id=:k
        """),
            params,
        )
    reject(lambda: snapshot_owner(many, review))
    # A malformed alias outside the reviewed keys must not evade coverage.
    with many.begin() as db:
        db.execute(
            text("""
            UPDATE public.ithute_developer_clients SET owner_ref=' ' || owner_ref
            WHERE id=:other
        """),
            params,
        )
    reject(lambda: snapshot_owner(many, review))
    for engine in many, candidate, recovered:
        engine.dispose()
    print(
        "Two disabled clients reconciled atomically across race, rollback and restore"
    )


if __name__ == "__main__":
    run()
