"""Run explicitly using python -m scripts.independence.test_hosting_project_seed."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from threading import Barrier
from uuid import uuid4


def check_quarantine(engine, tenant, key, actor):
    """Even a simulated manager cannot attach resources to an offline import."""
    from time import time
    from unittest.mock import Mock
    from fastapi import HTTPException
    from fastapi.testclient import TestClient
    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm.attributes import set_committed_value
    from sqlalchemy.orm import sessionmaker
    from ithute_hosting import create_app
    from ithute_hosting.service import Actor, Hosting, Package
    from ithute_hosting.projects import HostingProjectUpdate
    from ithute_hosting.storage import HostingProject
    from ithute_shared import ProductSession

    async def verify(token):
        if token == "simulated":
            return ProductSession(
                "hosting",
                str(actor),
                str(tenant),
                frozenset({"hosting.manage"}),
                int(time()) + 120,
            )

    plan = Package(
        tenant,
        uuid4(),
        "fixture",
        "Offline",
        True,
        1024,
        1000,
        512,
        2,
        2048,
        1,
        1024,
        2048,
    )
    unused = Mock(side_effect=AssertionError("Unexpected integration"))
    service = Hosting(sessionmaker(engine), lambda _: plan, unused, unused, unused)
    base = f"/api/v1/hosting/tenants/{tenant}"
    path = base + f"/projects/{key}"
    headers = {"Authorization": "Bearer simulated"}
    with TestClient(create_app(verify=verify, service=service)) as client:
        assert (
            client.patch(
                path, json={"status": "configured"}, headers=headers
            ).status_code
            == 409
        )
        assert (
            client.patch(
                path, json={"health_path": "/other"}, headers=headers
            ).status_code
            == 409
        )
        assert (
            client.post(
                base + "/databases",
                json={
                    "project_id": str(key),
                    "engine": "postgresql",
                    "name": "fixture",
                },
                headers=headers,
            ).status_code
            == 409
        )
        assert (
            client.post(
                path + "/deployment-preview",
                json={
                    "image_ref": "ghcr.io/ithute-stak/hosted-test@sha256:" + "a" * 64
                },
                headers=headers,
            ).status_code
            == 409
        )
    # Simulate a cached pre-restore instance. The direct service must lock and
    # refresh the actual row, even when the cache claims placement exists.
    with service.sessions() as db:
        cached = db.get(HostingProject, key)
        set_committed_value(cached, "node_id", uuid4())
        try:
            service.projects().update(
                db, tenant, key, HostingProjectUpdate(status="configured"), Actor(actor)
            )
        except HTTPException as error:
            assert error.status_code == 409 and cached.node_id is None
        else:
            raise AssertionError("Stale placement accepted")
        with engine.begin() as competing:
            try:
                competing.execute(
                    text(
                        "SELECT id FROM hosting.hosting_projects WHERE id=:id FOR UPDATE NOWAIT"
                    ),
                    {"id": key},
                )
            except OperationalError as error:
                assert error.orig.sqlstate == "55P03"
                competing.rollback()
            else:
                raise AssertionError("Concurrent project write was possible")
    unused.assert_not_called()


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from sqlalchemy import select, text, func
    from sqlalchemy.exc import IntegrityError, OperationalError
    from sqlalchemy.orm import Session
    from sqlalchemy import MetaData
    from ithute_hosting import storage as m
    from ithute_hosting.service import usage
    from ithute_shared.login import initialize
    from ithute_shared.login.organisations import initialize as registry, organisations
    from ithute_shared.login.storage import accounts
    from .hosting_project_seed import SuspendedProjectV1, snapshot, stage
    from .rehearse import disposable, snapshot as contents
    from .test_customer_profile_seed import check_visibility, reject

    tenant, user, membership, project, operator, other = [uuid4() for _ in range(6)]
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    approved = SuspendedProjectV1(
        project,
        tenant,
        "Synthetic",
        user,
        membership,
        "app-1",
        "app-1",
        "static",
        8080,
        1024,
        512,
        500,
        128,
        m.HOSTING_RULES_VERSION,
        now,
        now,
        now,
    )
    params = dict(t=tenant, u=user, m=membership, k=project, created=now, other=other)
    children = (
        "resource_reservations",
        "environment_variables",
        "deployments",
        "project_operations",
        "provisioning_workflows",
        "failover_attempts",
        "databases",
        "source_credentials",
        "sources",
        "builds",
        "source_webhooks",
    )
    with disposable() as (fresh, pg):
        source, target, wrong, restored = [
            fresh("projects_" + n) for n in ("source", "target", "wrong", "restored")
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
            # Mirror the host project column contract with no service dependencies.
            table = m.HostingProject.__table__.to_metadata(MetaData(), schema="public")
            table.create(db)
            db.execute(text("""
                ALTER TABLE public.hosting_projects
                  ADD CONSTRAINT project_tenant FOREIGN KEY (tenant_id) REFERENCES public.tenants(id),
                  ADD CONSTRAINT project_creator FOREIGN KEY (created_by_user_id) REFERENCES public.users(id),
                  ADD CONSTRAINT project_terms FOREIGN KEY (rules_accepted_by_user_id) REFERENCES public.users(id)
            """))
            # Another valid user cannot stand in for the approved terms acceptor.
            db.execute(
                text("INSERT INTO public.users VALUES (:other,true,:created)"), params
            )
            for suffix in children:
                db.execute(
                    text(
                        f"""CREATE TABLE public.hosting_{suffix}(
                    id uuid PRIMARY KEY, project_id uuid REFERENCES public.hosting_projects(id))"""
                    )
                )
            original = dict(
                id=project,
                tenant_id=tenant,
                name="app-1",
                slug="app-1",
                runtime="static",
                storage_mb=1024,
                memory_mb=512,
                cpu_millicores=500,
                pid_limit=128,
                rules_accepted_at=now,
                rules_accepted_by_user_id=user,
                created_by_user_id=user,
                created_at=now,
                updated_at=now,
                status="suspended",
            )
            db.execute(table.insert().values(**original))
        batch = snapshot(source, approved)
        assert batch == approved and "Synthetic" not in repr(batch)
        for change in (
            dict(tenant=other),
            dict(membership=other),
            dict(creator=other),
            dict(storage=True),
            dict(storage=2048),
            dict(memory=0),
            dict(rules="unknown"),
            dict(port=80),
            dict(runtime="invalid"),
            dict(accepted=now.replace(tzinfo=None)),
            dict(slug="app--1"),
        ):
            reject(lambda: snapshot(source, replace(approved, **change)))

        def refuse(mutate, reset):
            with source.begin() as db:
                db.execute(mutate, params)
            reject(lambda: snapshot(source, approved))
            with source.begin() as db:
                db.execute(reset, params)

        # The same relation and column names can mask a different dependency.
        child = "ALTER TABLE public.hosting_sources "
        link = "FOREIGN KEY (project_id) REFERENCES public.hosting_projects(id)"
        restore = (
            "DROP CONSTRAINT hosting_sources_project_id_fkey, ADD CONSTRAINT hosting_sources_project_id_fkey "
            + link
        )
        refuse(
            text(child + "ADD CONSTRAINT second_project_link " + link),
            text(child + "DROP CONSTRAINT second_project_link"),
        )
        refuse(
            text(child + restore + " NOT VALID"),
            text(child + "VALIDATE CONSTRAINT hosting_sources_project_id_fkey"),
        )
        with source.begin() as db:
            db.execute(
                text(
                    "ALTER TABLE public.hosting_projects ADD COLUMN legacy_id uuid UNIQUE"
                )
            )
        refuse(
            text(child + restore.replace("projects(id)", "projects(legacy_id)")),
            text(child + restore),
        )
        with source.begin() as db:
            db.execute(
                text("ALTER TABLE public.hosting_projects DROP COLUMN legacy_id")
            )
        refuse(
            text(
                "CREATE TABLE public.derived_source () INHERITS (public.hosting_sources)"
            ),
            text("DROP TABLE public.derived_source"),
        )
        refuse(
            text(child + "DROP CONSTRAINT hosting_sources_pkey"),
            text(child + "ADD PRIMARY KEY (id)"),
        )
        refuse(
            text("ALTER TABLE public.hosting_projects DROP CONSTRAINT project_creator"),
            text(
                "ALTER TABLE public.hosting_projects ADD CONSTRAINT project_creator "
                "FOREIGN KEY (created_by_user_id) REFERENCES public.users(id)"
            ),
        )
        refuse(
            text(
                "ALTER TABLE public.tenant_memberships DROP CONSTRAINT membership_pair"
            ),
            text(
                "ALTER TABLE public.tenant_memberships ADD CONSTRAINT membership_pair "
                "UNIQUE (tenant_id, user_id)"
            ),
        )
        refuse(
            text(
                "ALTER TABLE public.hosting_projects DROP CONSTRAINT uq_hosting_project_tenant_slug"
            ),
            text(
                "ALTER TABLE public.hosting_projects ADD CONSTRAINT uq_hosting_project_tenant_slug "
                "UNIQUE (tenant_id, slug)"
            ),
        )
        assert snapshot(source, approved) == batch
        for suffix in children:
            refuse(
                text(f"INSERT INTO public.hosting_{suffix} VALUES (:other,:k)"),
                text(f"DELETE FROM public.hosting_{suffix} WHERE project_id=:k"),
            )
        refuse(
            text(
                "CREATE TABLE public.unknown_link (id uuid REFERENCES public.hosting_projects(id))"
            ),
            text("DROP TABLE public.unknown_link"),
        )
        refuse(
            text("ALTER TABLE public.hosting_sources ENABLE ROW LEVEL SECURITY"),
            text("ALTER TABLE public.hosting_sources DISABLE ROW LEVEL SECURITY"),
        )
        refuse(
            text("UPDATE public.tenant_memberships SET status='suspended'"),
            text("UPDATE public.tenant_memberships SET status='active'"),
        )
        refuse(
            text("UPDATE public.users SET is_active=false"),
            text("UPDATE public.users SET is_active=true"),
        )
        refuse(
            table.insert().values(**dict(original, id=other, slug=" APP-1 ")),
            table.delete().where(table.c.id == other),
        )
        for field, value in (
            ("hostname", "blocked.invalid"),
            ("node_id", other),
            ("domain_id", other),
            ("source_repository", "blocked.invalid"),
            ("image_ref", "fixture"),
            ("start_command", "blocked"),
            ("build_command", "blocked"),
            ("source_branch", "other"),
            ("rules_accepted_by_user_id", other),
            ("status", "configured"),
            ("failover_policy", "auto"),
        ):
            with source.begin() as db:
                db.execute(table.update().values({field: value, "updated_at": now}))
            reject(lambda: snapshot(source, approved))
            with source.begin() as db:
                db.execute(
                    table.update().values(
                        {
                            field: original.get(
                                field,
                                {
                                    "source_branch": "main",
                                    "failover_policy": "manual",
                                }.get(field),
                            ),
                            "updated_at": now,
                        }
                    )
                )
        assert snapshot(source, approved) == batch
        initialize(wrong, "billing")
        initialize(target, "hosting")
        registry(target, "hosting")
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
            reject(lambda: stage(db, replace(batch, storage=2048), approved))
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
            db.execute(accounts.update().values(permissions=["hosting.manage"]))
            reject(lambda: apply(db))
            assert not db.execute(select(m.HostingProject.id)).all()
            db.rollback()
        # A matching row count alone cannot prove a safe destination.
        for change in (
            "ALTER TABLE product_login.deployment ENABLE ROW LEVEL SECURITY",
            "ALTER TABLE product_login.organisations DROP CONSTRAINT organisations_pkey",
            "ALTER TABLE product_login.accounts DROP CONSTRAINT accounts_tenant_subject_key",
            "CREATE TABLE public.other_users () INHERITS (product_login.accounts)",
            "ALTER TABLE hosting.hosting_accounts ENABLE ROW LEVEL SECURITY",
            "ALTER TABLE hosting.hosting_audit ENABLE ROW LEVEL SECURITY",
            "CREATE TABLE public.unmapped (parent uuid REFERENCES hosting.hosting_projects(id))",
            "CREATE TABLE public.inherited () INHERITS (hosting.hosting_projects)",
            "CREATE TRIGGER unexpected BEFORE UPDATE ON hosting.hosting_projects "
            "FOR EACH ROW EXECUTE FUNCTION suppress_redundant_updates_trigger()",
            "ALTER TABLE hosting.hosting_audit DROP CONSTRAINT hosting_audit_pkey",
            "ALTER TABLE hosting.hosting_databases DROP CONSTRAINT hosting_databases_tenant_id_project_id_fkey",
            "ALTER TABLE hosting.hosting_databases ENABLE ROW LEVEL SECURITY",
            "ALTER TABLE hosting.hosting_projects DROP CONSTRAINT uq_hosting_project_tenant_slug",
            "ALTER TABLE hosting.hosting_databases DROP CONSTRAINT hosting_databases_tenant_id_project_id_fkey, "
            "ADD FOREIGN KEY (project_id, tenant_id) REFERENCES hosting.hosting_projects(tenant_id,id)",
            "ALTER TABLE hosting.hosting_databases DROP CONSTRAINT hosting_databases_tenant_id_project_id_fkey, "
            "ADD FOREIGN KEY (tenant_id, project_id) REFERENCES hosting.hosting_projects(tenant_id,id) NOT VALID",
        ):
            with target.begin() as db:
                db.execute(text(change))
                reject(lambda: stage(db, batch, approved))
                reject(lambda: apply(db))
                assert not db.execute(select(m.HostingProject.id)).all()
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
                        text(
                            "LOCK TABLE hosting.hosting_databases IN ROW EXCLUSIVE MODE NOWAIT"
                        )
                    )
                except OperationalError as error:
                    assert error.orig.sqlstate == "55P03"
                    competitor.rollback()
                else:
                    raise AssertionError("Competing write lock was granted")
            db.rollback()
        with target.begin() as db:
            db.execute(text("ALTER TABLE hosting.hosting_audit ADD CHECK (false)"))
            try:
                apply(db)
            except IntegrityError:
                assert not db.execute(select(m.HostingProject.id)).all()
                assert not db.execute(select(m.Audit.id)).all()
            else:
                raise AssertionError("Audit failure must roll back the project")
            db.rollback()
        ready = Barrier(2)

        def concurrent(_):
            with target.begin() as db:
                ready.wait(timeout=15)
                return apply(db)["inserted"]

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(concurrent, range(2))) == [0, 1]
        for table, changes in (
            (m.HostingProject, dict(id=other)),
            (m.HostingProject, dict(tenant_id=other)),
            (m.HostingProject, dict(storage_mb=2048)),
            (m.Audit, dict(details="changed")),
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
                    assert count == int(
                        table.name
                        in ("hosting_accounts", "hosting_projects", "hosting_audit")
                    )
                assert db.execute(
                    select(accounts.c.active, accounts.c.permissions)
                ).one() == (False, [])
                assert db.scalar(select(organisations.c.active)) is False
            with Session(engine) as db:
                row = db.get(m.HostingProject, project)
                assert row.status == "suspended" and row.node_id is None
                assert row.rules_accepted_by_user_id == user
                assert usage(db, tenant) == dict(
                    hosted_projects=1,
                    hosting_storage_bytes=1024**3,
                    hosting_database_count=0,
                    hosting_database_storage_bytes=0,
                    hosting_source_storage_bytes=0,
                )
                assert not any(usage(db, other).values())

        verify(target)
        pg("pg_dump", "-Fc", "-f", "fixture.dump", "projects_target")
        pg(
            "pg_restore",
            "--single-transaction",
            "--exit-on-error",
            "-d",
            "projects_restored",
            "fixture.dump",
        )
        assert contents(target) == contents(restored)
        check_quarantine(restored, tenant, project, operator)
        assert contents(target) == contents(restored)
        verify(restored)
        assert snapshot(source, approved) == batch
        for engine in (source, target, wrong, restored):
            engine.dispose()
    print(
        "Suspended project v1 passed 11 dependency vetoes, scope, rollback, race and restore"
    )


if __name__ == "__main__":
    run()
