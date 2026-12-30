"""Offline staging of suspended, unplaced Hosting project metadata only."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
import json
import re
from uuid import UUID

from sqlalchemy import func, or_, select, text

from ithute_hosting import storage as m
from ithute_hosting.projects import HostingProjectCreate
from ithute_shared.login.organisations import organisations
from ithute_shared.login.storage import accounts

from .source_contract import freeze_source, require_current_target, require_keys
from .target_contract import require_history_store, require_owner_store

ACTION = "seed.hosting.suspended.v1"
INVENTORY_ACTION = "seed.hosting.suspended.v2"
MULTI_CREATOR_ACTION = "seed.hosting.suspended.v3"
# Each of these host relations can still own state even after a node is detached.
CHILDREN = (
    "hosting_resource_reservations",
    "hosting_environment_variables",
    "hosting_deployments",
    "hosting_project_operations",
    "hosting_provisioning_workflows",
    "hosting_failover_attempts",
    "hosting_databases",
    "hosting_source_credentials",
    "hosting_sources",
    "hosting_builds",
    "hosting_source_webhooks",
)


@dataclass(frozen=True, repr=False)
class SuspendedProjectV1:
    key: UUID
    tenant: UUID
    company: str
    creator: UUID
    membership: UUID
    name: str
    slug: str
    runtime: str
    port: int
    storage: int
    memory: int
    cpu: int
    pids: int
    rules: str
    accepted: datetime
    created: datetime
    updated: datetime

    def validate(self):
        if (
            any(
                type(v) is not UUID or not v.int
                for v in (self.key, self.tenant, self.creator, self.membership)
            )
            or any(
                type(v) is not datetime or v.utcoffset() is None
                for v in (self.accepted, self.created, self.updated)
            )
            or not self.created <= self.accepted <= self.updated
            or self.rules != m.HOSTING_RULES_VERSION
            or any(
                type(v) is not str or v.strip() != v or not v.isprintable()
                for v in (self.name, self.company, self.slug, self.runtime)
            )
            or not 1 <= len(self.company) <= 150
            or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", self.slug)
        ):
            raise ValueError("Invalid suspended project manifest")
        # Validate the product limits only. No placement or subscription is created.
        try:
            HostingProjectCreate.model_validate(
                dict(
                    name=self.name,
                    slug=self.slug,
                    runtime=self.runtime,
                    container_port=self.port,
                    storage_mb=self.storage,
                    memory_mb=self.memory,
                    cpu_millicores=self.cpu,
                    pid_limit=self.pids,
                    accept_hosting_rules=True,
                ),
                strict=True,
            )
        except ValueError:
            raise ValueError("Unsupported project dimensions") from None


def snapshot(source, approved):
    """Verify one selected project against a complete, separately trusted snapshot."""
    if type(approved) is not SuspendedProjectV1:
        raise ValueError("Reviewed project required")
    approved.validate()
    with _frozen_projects(source) as db:
        return _read_project(db, approved)


@contextmanager
def _frozen_projects(source, *, capacity=False):
    expected = {"hosting_projects", "tenants", "users", "tenant_memberships", *CHILDREN}
    if capacity:
        expected.update(("tenant_subscriptions", "billing_plans"))
    with source.connect() as db, db.begin():
        freeze_source(db)
        # Only repository-defined identifiers enter this statement. Lock the
        # complete read set before inspecting the catalog or selecting any rows.
        relations = ", ".join("ONLY public." + name for name in sorted(expected))
        db.execute(text("LOCK TABLE " + relations + " IN ACCESS SHARE MODE"))
        require_keys(
            db,
            expected,
            {
                ("hosting_projects", ("tenant_id", "slug")),
                ("tenant_memberships", ("tenant_id", "user_id")),
            },
            {
                ("hosting_projects", "tenant_id", "tenants"),
                ("hosting_projects", "created_by_user_id", "users"),
                ("hosting_projects", "rules_accepted_by_user_id", "users"),
                ("tenant_memberships", "tenant_id", "tenants"),
                ("tenant_memberships", "user_id", "users"),
            },
        )
        refs = db.execute(text("""
            SELECT n.nspname, c.relname, a.attname, cardinality(f.conkey),
                   parent.attname, f.convalidated
              FROM pg_catalog.pg_constraint f
              JOIN pg_catalog.pg_class c ON f.conrelid = c.oid
              JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
              JOIN pg_catalog.pg_attribute a
                ON a.attrelid = c.oid AND a.attnum = f.conkey[1]
              JOIN pg_catalog.pg_attribute parent
                ON parent.attrelid = f.confrelid AND parent.attnum = f.confkey[1]
             WHERE f.contype = 'f' AND f.confrelid = 'public.hosting_projects'::regclass
        """)).all()
        if len(refs) != len(CHILDREN) or set(refs) != {
            ("public", name, "project_id", 1, "id", True) for name in CHILDREN
        }:
            raise ValueError("Project dependency schema changed")
        yield db


def _read_project(db, approved):
    for name in CHILDREN:
        # Relation names are module constants. Never read payloads or secrets.
        if db.scalar(
            text(f"SELECT EXISTS (SELECT 1 FROM public.{name} WHERE project_id=:key)"),
            {"key": approved.key},
        ):
            raise ValueError("Project has dependent records")
    rows = db.execute(
        text("""
        SELECT p.id, t.id, t.name, u.id, m.id, p.name, p.slug, p.runtime,
               p.container_port, p.storage_mb, p.memory_mb, p.cpu_millicores,
               p.pid_limit, p.rules_version, p.rules_accepted_at, p.created_at, p.updated_at
        FROM public.hosting_projects p
        JOIN public.tenants t ON t.id = p.tenant_id
        JOIN public.users u ON u.id = p.created_by_user_id
        JOIN public.tenant_memberships m ON m.tenant_id = t.id AND m.user_id = u.id
        WHERE p.id = :key AND t.id = :tenant AND p.status = 'suspended'
          AND p.node_id IS NULL AND p.domain_id IS NULL AND p.hostname IS NULL
          AND p.source_repository IS NULL AND p.source_branch = 'main'
          AND p.build_command IS NULL AND p.start_command IS NULL
          AND p.image_ref IS NULL AND p.health_path = '/' AND p.failover_policy = 'manual'
          AND p.rules_accepted_by_user_id = u.id
          AND t.status::text = 'active' AND t.approved_at <= p.created_at
          AND t.rejected_at IS NULL AND t.rejection_reason IS NULL
          AND u.is_active AND m.status::text = 'active'
          AND u.created_at <= p.created_at AND m.created_at <= p.created_at
          AND NOT EXISTS (
              SELECT 1 FROM public.hosting_projects other
              WHERE other.tenant_id = p.tenant_id AND other.id <> p.id
                AND lower(btrim(other.slug, :padding)) = p.slug
          )
        LIMIT 2
    """),
        dict(key=approved.key, tenant=approved.tenant, padding=" \t\r\n\f\v"),
    ).all()
    if len(rows) != 1:
        raise ValueError("Missing, linked or ambiguous project")
    candidate = SuspendedProjectV1(*rows[0])
    candidate.validate()
    if candidate != approved:
        raise ValueError("Project changed since approval")
    return candidate


def stage(db, batch, approved, *, apply=False, operator=None):
    """Use one caller-owned transaction per reviewed project. Never commit or dispatch."""
    require_current_target(db)
    if (
        not db.in_transaction()
        or type(apply) is not bool
        or type(batch) is not SuspendedProjectV1
        or type(approved) is not SuspendedProjectV1
        or (
            apply
            and (
                type(operator) is not UUID
                or not operator.int
                or operator == batch.creator
            )
        )
    ):
        raise ValueError("Expected transaction, v1 manifests and independent operator")
    batch.validate()
    approved.validate()
    if batch != approved:
        raise ValueError("Project manifest mismatch")

    require_owner_store(db, "hosting", m.Account.__table__, apply=apply)
    with db.begin_nested():
        require_history_store(
            db,
            m.HostingProject.__table__,
            m.Audit.__table__,
            m.HostingDatabase.__table__,
            apply=apply,
        )
        return _stage_locked(db, batch, apply=apply, operator=operator)


def _stage_locked(
    db,
    batch,
    *,
    apply,
    operator,
    capacity=None,
    reviewer=None,
    inventory_action=INVENTORY_ACTION,
):
    """Both public callers pin the stores and hold an outer savepoint."""

    def rows(stmt):
        return db.execute(stmt.with_for_update() if apply else stmt).all()

    tenant = str(batch.tenant)
    if rows(
        select(organisations.c.name, organisations.c.active).where(
            organisations.c.tenant == tenant
        )
    ) != [(batch.company, False)]:
        raise ValueError("Inactive matching organisation required")
    if rows(select(m.Account.tenant_id).where(m.Account.tenant_id == batch.tenant)) != [
        (batch.tenant,)
    ]:
        raise ValueError("Missing Hosting account")
    if rows(
        select(accounts.c.active, accounts.c.permissions).where(
            accounts.c.tenant == tenant, accounts.c.subject == str(batch.creator)
        )
    ) != [(False, [])]:
        raise ValueError("Inactive creator mapping without permissions required")

    projects = m.HostingProject.__table__
    audit = m.Audit.__table__
    values = dict(
        id=batch.key,
        tenant_id=batch.tenant,
        node_id=None,
        domain_id=None,
        name=batch.name,
        slug=batch.slug,
        hostname=None,
        runtime=batch.runtime,
        source_repository=None,
        source_branch="main",
        build_command=None,
        start_command=None,
        image_ref=None,
        container_port=batch.port,
        health_path="/",
        storage_mb=batch.storage,
        memory_mb=batch.memory,
        cpu_millicores=batch.cpu,
        pid_limit=batch.pids,
        status="suspended",
        failover_policy="manual",
        rules_version=batch.rules,
        rules_accepted_at=batch.accepted,
        rules_accepted_by_user_id=batch.creator,
        created_by_user_id=batch.creator,
        created_at=batch.created,
        updated_at=batch.updated,
    )
    action = ACTION if capacity is None else inventory_action
    evidence = dict(membership=str(batch.membership), rules=batch.rules)
    if capacity is not None:
        evidence.update(capacity)
    details = json.dumps(evidence, sort_keys=True)

    def matches():
        existing = rows(
            select(projects).where(
                or_(
                    projects.c.id == batch.key,
                    (projects.c.tenant_id == batch.tenant)
                    & (
                        func.lower(func.btrim(projects.c.slug, " \t\r\n\f\v"))
                        == batch.slug
                    ),
                )
            )
        )
        events = rows(select(audit).where(audit.c.resource_id == batch.key))
        if rows(
            select(m.HostingDatabase.id).where(
                m.HostingDatabase.project_id == batch.key
            )
        ):
            raise ValueError("Unexpected project database")
        if not existing and not events:
            return False
        if (
            len(existing) != 1
            or dict(existing[0]._mapping) != values
            or len(events) != 1
            or events[0].tenant_id != batch.tenant
            or events[0].action != action
            or (capacity is not None and events[0].actor != reviewer)
            or events[0].resource != "hosting_project"
            or events[0].actor == batch.creator
            or not events[0].actor.int
            or (apply and events[0].actor != operator)
            or events[0].details != details
        ):
            raise ValueError("Project or provenance conflict")
        return True

    existing = matches()
    if apply and not existing:
        db.execute(projects.insert().values(**values))
        db.execute(
            audit.insert().values(
                tenant_id=batch.tenant,
                actor=operator,
                action=action,
                resource="hosting_project",
                resource_id=batch.key,
                details=details,
            )
        )
        if not matches():
            raise ValueError("Project reconciliation failed")
    return dict(source=1, matched=int(existing), inserted=int(apply and not existing))
