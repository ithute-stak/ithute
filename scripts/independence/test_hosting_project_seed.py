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


def check_capacity(fresh, pg, source, legacy, first, operator):
    """Two individually valid projects consume one complete manual allowance."""
    from datetime import timedelta
    from sqlalchemy import MetaData, select, text, func
    from sqlalchemy.exc import IntegrityError, OperationalError
    from ithute_hosting import storage as m
    from ithute_shared.login import initialize
    from ithute_shared.login.organisations import initialize as registry, organisations
    from ithute_shared.login.storage import accounts
    from .hosting_capacity_seed import (
        CapacityV2,
        SuspendedInventoryV2,
        snapshot_inventory,
        stage_inventory,
    )
    from .hosting_project_seed import stage
    from .rehearse import snapshot as contents
    from .test_customer_profile_seed import check_visibility, reject

    tenant, now = first.tenant, first.created
    second = replace(first, key=uuid4(), name="app-2", slug="app-2", storage=512)
    capacity = CapacityV2(
        tenant,
        uuid4(),
        uuid4(),
        "fixture",
        2,
        1536,
        512,
        500,
        128,
        now,
        now + timedelta(days=30),
        now,
        now,
        first.creator,
        first.membership,
        "tenant_admin",
        now,
    )
    approved = SuspendedInventoryV2(capacity, (first, second), now, operator)
    params = dict(
        t=tenant,
        s=capacity.subscription,
        plan=capacity.plan,
        created=now,
        end=capacity.period_end,
    )
    with source.begin() as db:
        db.execute(
            text(
                "ALTER TABLE public.tenant_memberships ADD COLUMN role text DEFAULT 'tenant_admin'"
            )
        )
        db.execute(
            text(
                """CREATE TABLE public.billing_plans(
            id uuid PRIMARY KEY, code text UNIQUE, included_hosted_projects integer,
            hosting_storage_mb integer, hosting_memory_mb_per_project integer,
            hosting_cpu_millicores_per_project integer, hosting_pids_per_project integer,
            is_active boolean, allow_metered_overages boolean, created_at timestamptz, updated_at timestamptz)"""
            )
        )
        db.execute(text("""CREATE TABLE public.tenant_subscriptions(
            id uuid PRIMARY KEY, tenant_id uuid UNIQUE REFERENCES public.tenants,
            plan_id uuid REFERENCES public.billing_plans, base_plan_id uuid, pending_plan_id uuid,
            pending_plan_effective_at timestamptz, status text, provider text, provider_customer_id text,
            provider_subscription_id text, cancel_at_period_end boolean, past_due_since timestamptz,
            grace_ends_at timestamptz, current_period_start timestamptz, current_period_end timestamptz,
            created_at timestamptz, updated_at timestamptz)"""))
        db.execute(
            text("""INSERT INTO public.billing_plans VALUES (
            :plan,'fixture',2,1536,512,500,128,true,false,:created,:created)"""),
            params,
        )
        db.execute(
            text(
                """INSERT INTO public.tenant_subscriptions (
            id,tenant_id,plan_id,status,provider,cancel_at_period_end,
            current_period_start,current_period_end,created_at,updated_at)
            VALUES (:s,:t,:plan,'active','manual',false,:created,:end,:created,:created)"""
            ),
            params,
        )
        projects = m.HostingProject.__table__.to_metadata(MetaData(), schema="public")
        clone = dict(
            db.execute(select(projects).where(projects.c.id == first.key))
            .mappings()
            .one()
        )
        clone.update(
            id=second.key, name=second.name, slug=second.slug, storage_mb=second.storage
        )
        db.execute(projects.insert(), clone)

    batch = snapshot_inventory(source, approved)
    assert batch == approved and "Synthetic" not in repr(batch)
    for change in (
        dict(project_count=1),
        dict(storage_mb=1535),
        dict(memory_mb=511),
        dict(cpu_millicores=499),
        dict(pids=127),
        dict(storage_mb=True),
        dict(role="auditor"),
        dict(tenant=uuid4()),
        dict(membership=uuid4()),
        dict(joined=now + timedelta(seconds=1)),
        dict(period_end=now),
    ):
        review = replace(approved, capacity=replace(capacity, **change))
        # Test the capacity policy even if a changed extract would also fail.
        reject(review.validate)
        reject(lambda: snapshot_inventory(source, review))
    for change in (
        dict(plan=uuid4()),
        dict(subscription=uuid4()),
        dict(storage_mb=2048),
    ):
        review = replace(approved, capacity=replace(capacity, **change))
        reject(lambda: snapshot_inventory(source, review))
    for change in (
        dict(projects=(first, replace(second, key=first.key))),
        dict(projects=(first, replace(second, slug=first.slug))),
        dict(projects=(first, replace(second, creator=uuid4()))),
        dict(operator=first.creator),
        dict(captured=capacity.period_end),
    ):
        reject(replace(approved, **change).validate)
        reject(lambda: snapshot_inventory(source, replace(approved, **change)))
    partial = replace(approved, projects=(first,))
    partial.validate()
    reject(lambda: snapshot_inventory(source, partial))

    for table, change, reset in (
        ("billing_plans", "is_active=false", "is_active=true"),
        (
            "billing_plans",
            "allow_metered_overages=true",
            "allow_metered_overages=false",
        ),
        ("billing_plans", "hosting_storage_mb=2048", "hosting_storage_mb=1536"),
        ("tenant_memberships", "role='auditor'", "role='tenant_admin'"),
        ("tenant_subscriptions", "pending_plan_id=plan_id", "pending_plan_id=NULL"),
        (
            "tenant_subscriptions",
            "provider_subscription_id='synthetic'",
            "provider_subscription_id=NULL",
        ),
        ("tenant_subscriptions", "status='past_due'", "status='active'"),
        (
            "tenant_subscriptions",
            "cancel_at_period_end=true",
            "cancel_at_period_end=false",
        ),
    ):
        with source.begin() as db:
            db.execute(text(f"UPDATE public.{table} SET {change}"))
        reject(lambda: snapshot_inventory(source, approved))
        with source.begin() as db:
            db.execute(text(f"UPDATE public.{table} SET {reset}"))
    with source.begin() as db:
        db.execute(
            text("INSERT INTO public.hosting_builds VALUES(:id,:key)"),
            dict(id=uuid4(), key=second.key),
        )
    reject(lambda: snapshot_inventory(source, approved))
    with source.begin() as db:
        db.execute(
            text("DELETE FROM public.hosting_builds WHERE project_id=:key"),
            dict(key=second.key),
        )
    assert snapshot_inventory(source, approved) == batch

    def preview(db):
        return stage_inventory(db, batch, approved)

    def apply(db):
        return stage_inventory(db, batch, approved, apply=True, operator=operator)

    def counts(db):
        return tuple(
            db.scalar(select(func.count()).select_from(table))
            for table in (m.HostingProject, m.Audit)
        )

    with legacy.begin() as db:
        reject(lambda: apply(db))
    target, restored = fresh("capacity_target"), fresh("capacity_restored")
    initialize(target, "hosting")
    registry(target, "hosting")
    m.initialize(target)
    with target.begin() as db:
        db.execute(
            organisations.insert().values(
                tenant=str(tenant), name=first.company, active=False
            )
        )
        db.execute(m.Account.__table__.insert().values(tenant_id=tenant))
        reject(lambda: apply(db))
        db.execute(
            accounts.insert().values(
                id=str(uuid4()),
                tenant=str(tenant),
                subject=str(first.creator),
                username="fixture",
                active=False,
                permissions=[],
            )
        )
        reject(
            lambda: stage_inventory(db, batch, approved, apply=True, operator=uuid4())
        )
        reject(lambda: stage_inventory(db, replace(batch, operator=uuid4()), approved))
        reject(lambda: stage_inventory(db, first, approved))
        assert preview(db) == dict(
            source=2, matched=0, inserted=0, projected_storage_mb=1536
        )
        assert counts(db) == (0, 0)
    check_visibility(
        source, target, lambda e: snapshot_inventory(e, approved), preview, apply
    )
    with target.begin() as db:
        db.execute(accounts.update().values(permissions=["hosting.manage"]))
        reject(lambda: apply(db))
        db.rollback()
    with target.begin() as db:
        db.execute(
            m.Source.__table__.insert().values(
                tenant_id=tenant, source_type="zip", size_bytes=1, status="ready"
            )
        )
        reject(lambda: apply(db))
        db.rollback()
    with target.begin() as db:
        assert apply(db)["inserted"] == 2
        with target.begin() as competitor:
            try:
                competitor.execute(
                    text(
                        "LOCK TABLE hosting.hosting_sources IN ROW EXCLUSIVE MODE NOWAIT"
                    )
                )
            except OperationalError as exc:
                assert exc.orig.sqlstate == "55P03"
                competitor.rollback()
            else:
                raise AssertionError("Concurrent source attachment was allowed")
        db.rollback()
    with target.begin() as db:
        assert counts(db) == (0, 0)
        db.execute(
            text(
                f"ALTER TABLE hosting.hosting_audit ADD CHECK (resource_id <> '{second.key}'::uuid)"
            )
        )
        try:
            apply(db)
        except IntegrityError:
            assert counts(db) == (0, 0)
        else:
            raise AssertionError("Expected failure on the second audit")
        db.rollback()

    barrier = Barrier(2)

    def compete(_):
        with target.begin() as db:
            barrier.wait(timeout=15)
            return apply(db)["inserted"]

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(compete, range(2))) == [0, 2]
    for table, condition in (
        (m.HostingProject, m.HostingProject.id),
        (m.Audit, m.Audit.resource_id),
    ):
        with target.begin() as db:
            db.execute(table.__table__.delete().where(condition == second.key))
            reject(lambda: apply(db))
            db.rollback()
    with target.begin() as db:
        db.execute(
            m.HostingProject.__table__.delete().where(m.HostingProject.id == second.key)
        )
        db.execute(m.Audit.__table__.delete().where(m.Audit.resource_id == second.key))
        reject(lambda: apply(db))
        assert counts(db) == (1, 1)
        db.rollback()
    for drift in (
        dict(actor=uuid4()),
        dict(details="{}"),
        dict(action="seed.hosting.suspended.v1"),
    ):
        with target.begin() as db:
            db.execute(
                m.Audit.__table__.update()
                .where(m.Audit.resource_id == second.key)
                .values(**drift)
            )
            reject(lambda: preview(db))
            reject(lambda: apply(db))
            db.rollback()
    with target.begin() as db:
        reject(lambda: stage(db, first, first))
        for revision in (
            replace(batch, operator=uuid4()),
            replace(batch, capacity=replace(capacity, storage_mb=2048)),
        ):
            reject(lambda: stage_inventory(db, revision, revision))
    pg("pg_dump", "-Fc", "-f", "capacity.dump", "capacity_target")
    pg(
        "pg_restore",
        "--single-transaction",
        "--exit-on-error",
        "-d",
        "capacity_restored",
        "capacity.dump",
    )
    assert contents(target) == contents(restored)
    for engine in (target, restored):
        with engine.begin() as db:
            assert apply(db) == dict(
                source=2, matched=2, inserted=0, projected_storage_mb=1536
            )
            assert counts(db) == (2, 2)
            assert db.execute(
                select(accounts.c.active, accounts.c.permissions)
            ).one() == (False, [])
            assert set(db.scalars(select(m.HostingProject.id))) == {
                first.key,
                second.key,
            }
    check_quarantine(restored, tenant, second.key, operator)
    assert contents(target) == contents(restored)
    check_multiple_creators(fresh, pg, source, approved)
    target.dispose()
    restored.dispose()
    print(
        "Hosting v2 passed complete plan, two suspended projects, ownership, race, rollback and restore"
    )


def check_multiple_creators(fresh, pg, source, original):
    """A complete tenant keeps one shared capacity across distinct creators."""
    import json
    from datetime import timedelta
    from sqlalchemy import func, select, text
    from ithute_hosting import storage as m
    from ithute_shared.login import initialize, lifecycle, organisations
    from ithute_shared.security import initialize as controls
    from . import member_seed, organisation_seed
    from ithute_shared.login.storage import accounts
    from .hosting_capacity_seed import (
        stage_rostered_inventory,
        SuspendedInventoryV3,
        snapshot_inventory,
        stage_inventory,
    )
    from .hosting_project_seed import MULTI_CREATOR_ACTION, INVENTORY_ACTION
    from .rehearse import snapshot as contents
    from .test_customer_profile_seed import check_visibility, reject

    first, prior = original.projects
    second = replace(prior, creator=uuid4(), membership=uuid4())
    limit = original.capacity

    def member(project):
        return member_seed.MemberV1(
            project.membership,
            project.creator,
            "tenant_admin",
            project.created,
            project.created,
        )

    actor = member(second)

    def directory(other=actor):
        return member_seed.RosterV1(
            "hosting",
            first.tenant,
            first.company,
            first.created,
            original.captured,
            original.operator,
            tuple(sorted((member(first), other), key=lambda r: r.membership)),
        )

    approved = SuspendedInventoryV3(limit, (first, second), directory())
    params = dict(
        tenant=first.tenant,
        key=second.key,
        creator=actor.user,
        member=actor.membership,
        joined=actor.joined,
        first=first.creator,
    )
    with source.begin() as db:
        db.execute(
            text("INSERT INTO public.users VALUES (:creator,true,:joined)"), params
        )
        db.execute(
            text(
                "INSERT INTO public.tenant_memberships VALUES (:member,:creator,:tenant,'active',:joined,'tenant_admin')"
            ),
            params,
        )
        assert (
            db.execute(
                text(
                    """UPDATE public.hosting_projects
          SET created_by_user_id=:creator,rules_accepted_by_user_id=:creator WHERE id=:key"""
                ),
                params,
            ).rowcount
            == 1
        )

        db.execute(
            text(
                "ALTER TABLE public.users ADD COLUMN is_platform_owner boolean NOT NULL DEFAULT false"
            )
        )
    reject(lambda: snapshot_inventory(source, original))
    batch = snapshot_inventory(source, approved)
    assert batch == approved and "Synthetic" not in repr(batch)
    for change in (
        dict(roster=replace(directory(), operator=actor.user)),
        dict(capacity=replace(limit, storage_mb=1535)),
        dict(capacity=replace(limit, project_count=1)),
        dict(projects=(first, replace(second, key=first.key))),
        dict(projects=(first, replace(second, slug=first.slug))),
        dict(projects=(first, replace(second, tenant=uuid4()))),
        dict(projects=(first, replace(second, membership=first.membership))),
        dict(projects=(first, prior)),
        dict(roster=replace(directory(), product="domains")),
        dict(roster=directory(replace(actor, role="auditor"))),
        dict(
            roster=directory(
                replace(actor, joined=second.created + timedelta(seconds=1))
            )
        ),
        dict(roster=directory(replace(actor, membership=first.membership))),
        dict(roster=directory(replace(actor, user=first.creator))),
    ):
        reject(lambda: replace(approved, **change).validate())

    for table, selector, drift, undo in (
        ("tenant_memberships", ":member", "role='auditor'", "role='tenant_admin'"),
        ("tenant_memberships", ":member", "status='suspended'", "status='active'"),
        (
            "tenant_memberships",
            ":member",
            "created_at=:joined + interval '1 second'",
            "created_at=:joined",
        ),
        ("users", ":creator", "is_active=false", "is_active=true"),
        ("users", ":creator", "is_platform_owner=true", "is_platform_owner=false"),
        (
            "hosting_projects",
            ":key",
            "rules_accepted_by_user_id=:first",
            "rules_accepted_by_user_id=:creator",
        ),
    ):
        with source.begin() as db:
            assert (
                db.execute(
                    text(f"UPDATE public.{table} SET {drift} WHERE id={selector}"),
                    params,
                ).rowcount
                == 1
            )
        reject(lambda: snapshot_inventory(source, approved))
        with source.begin() as db:
            assert (
                db.execute(
                    text(f"UPDATE public.{table} SET {undo} WHERE id={selector}"),
                    params,
                ).rowcount
                == 1
            )
    assert snapshot_inventory(source, approved) == batch

    def preview(db):
        return stage_rostered_inventory(db, source, approved)

    def apply(db):
        return stage_rostered_inventory(
            db, source, approved, apply=True, operator=approved.operator
        )

    def counts(db):
        return tuple(
            db.scalar(select(func.count()).select_from(model))
            for model in (m.HostingProject, m.Audit)
        )

    target, restored = fresh("group_projects"), fresh("restored_group")
    initialize(target, "hosting")
    organisations.initialize(target, "hosting")
    lifecycle.initialize(target, "hosting")
    controls(target, "hosting")
    m.initialize(target)
    with target.begin() as db:
        organisation_seed.stage(
            db,
            organisation_seed.snapshot(source, "hosting", [first.tenant]),
            apply=True,
        )
        db.execute(m.Account.__table__.insert().values(tenant_id=first.tenant))
        reject(lambda: apply(db))
        assert counts(db) == (0, 0)
        assert (
            member_seed.stage(
                db, source, approved.roster, apply=True, operator=approved.operator
            )["inserted"]
            == 2
        )
        reject(lambda: stage_inventory(db, batch, approved))
    check_visibility(
        source,
        target,
        lambda engine: snapshot_inventory(engine, approved),
        preview,
        apply,
    )
    with target.begin() as db:
        reject(lambda: stage_inventory(db, batch, original))
        reject(
            lambda: stage_rostered_inventory(
                db, source, approved, apply=True, operator=actor.user
            )
        )
        assert preview(db) == dict(
            source=2, matched=0, inserted=0, projected_storage_mb=1536
        )
        assert apply(db)["inserted"] == 2
        db.rollback()
    with target.begin() as db:
        assert counts(db) == (0, 0)
        db.execute(
            accounts.update()
            .where(accounts.c.subject == str(actor.user))
            .values(permissions=["hosting.manage"])
        )
        reject(lambda: apply(db))
        assert counts(db) == (0, 0)
        db.rollback()
    gate = Barrier(2)

    def compete(_):
        with target.begin() as db:
            gate.wait(timeout=10)
            return apply(db)["inserted"]

    with ThreadPoolExecutor(2) as workers:
        assert sorted(workers.map(compete, range(2))) == [0, 2]
    pg("pg_dump", "-Fc", "-f", "group.dump", "group_projects")
    pg("pg_restore", "-e", "-1", "-d", "restored_group", "group.dump")
    assert contents(target) == contents(restored)
    for engine in (target, restored):
        with engine.begin() as db:
            assert apply(db) == dict(
                source=2, matched=2, inserted=0, projected_storage_mb=1536
            )
            assert counts(db) == (2, 2)
            assert db.execute(
                select(accounts.c.active, accounts.c.permissions)
            ).all() == [(False, []), (False, [])]
            assert set(
                db.execute(
                    select(
                        m.HostingProject.id,
                        m.HostingProject.created_by_user_id,
                        m.HostingProject.status,
                    )
                )
            ) == {(p.key, p.creator, "suspended") for p in batch.projects}
            events = {
                key: json.loads(details)
                for key, details in db.execute(
                    select(m.Audit.resource_id, m.Audit.details).where(
                        m.Audit.action == MULTI_CREATOR_ACTION
                    )
                )
            }
            assert len({e["inventory_sha256"] for e in events.values()}) == 1
            for project in batch.projects:
                assert events[project.key]["capacity"]["creator"] == str(
                    project.creator
                )
                assert events[project.key]["membership"] == str(project.membership)
            reversed_review = replace(batch, projects=(second, first))
            assert stage_rostered_inventory(db, source, reversed_review)["matched"] == 2
    audit = m.Audit.__table__
    projects = m.HostingProject.__table__
    with source.begin() as db:
        db.execute(
            text("UPDATE public.users SET is_platform_owner=true WHERE id=:creator"),
            params,
        )
    with restored.begin() as db:
        reject(lambda: preview(db))
        reject(lambda: apply(db))
        assert counts(db) == (2, 2)
    with source.begin() as db:
        db.execute(
            text("UPDATE public.users SET is_platform_owner=false WHERE id=:creator"),
            params,
        )
    with restored.begin() as db:
        for fault in (
            accounts.update()
            .where(accounts.c.subject == str(actor.user))
            .values(id=uuid4().hex),
            audit.update()
            .where(audit.c.resource_id == second.key)
            .values(action=INVENTORY_ACTION),
            audit.update()
            .where(audit.c.resource_id == first.key)
            .values(actor=actor.user),
            accounts.update()
            .where(accounts.c.subject == str(actor.user))
            .values(active=True),
        ):
            with db.begin_nested() as simulation:
                assert db.execute(fault).rowcount == 1
                reject(lambda: preview(db))
                reject(lambda: apply(db))
                simulation.rollback()
        db.execute(audit.delete().where(audit.c.resource_id == second.key))
        db.execute(projects.delete().where(projects.c.id == second.key))
        reject(lambda: apply(db))
        assert counts(db) == (1, 1)
        db.rollback()
    check_quarantine(restored, first.tenant, second.key, approved.operator)
    assert contents(target) == contents(restored)
    target.dispose()
    restored.dispose()
    print(
        "Hosting v3 passed two creators, shared capacity, authority drift, rollback, race, quarantine and restored replay"
    )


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
                reject(lambda: stage(db, batch, approved, apply=True, operator=uuid4()))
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
        check_capacity(fresh, pg, source, target, approved, operator)
        for engine in (source, target, wrong, restored):
            engine.dispose()
    print(
        "Suspended project v1 passed 11 dependency vetoes, scope, rollback, race and restore"
    )


if __name__ == "__main__":
    run()
