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


if __name__ == "__main__":
    run()
