"""Rehearse a whole, unplaced Hosting inventory against one reviewed manual plan.

The source and target are separate frozen fixtures. This projects resource limits
only. No billing, account activation, placement or application startup path.
"""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select, text
from ithute_hosting import storage as m
from ithute_hosting.metering import project_usage
from ithute_identity.policy import has_permission

from .hosting_project_seed import (
    ACTION,
    INVENTORY_ACTION,
    SuspendedProjectV1,
    _frozen_projects,
    _read_project,
    _stage_locked,
)
from .source_contract import require_current_target, require_keys
from .target_contract import require_history_store, require_owner_store


@dataclass(frozen=True, repr=False)
class CapacityV2:
    tenant: UUID
    subscription: UUID
    plan: UUID
    code: str
    project_count: int
    storage_mb: int
    memory_mb: int
    cpu_millicores: int
    pids: int
    period_start: datetime
    period_end: datetime
    plan_updated: datetime
    subscription_updated: datetime
    creator: UUID
    membership: UUID
    role: str
    joined: datetime

    def validate(self):
        ids = (self.tenant, self.subscription, self.plan, self.creator, self.membership)
        limits = (
            self.project_count,
            self.storage_mb,
            self.memory_mb,
            self.cpu_millicores,
            self.pids,
        )
        times = (
            self.period_start,
            self.period_end,
            self.plan_updated,
            self.subscription_updated,
            self.joined,
        )
        if (
            any(type(key) is not UUID or not key.int for key in ids)
            or any(type(n) is not int or not 0 < n < 2**31 for n in limits)
            or any(type(t) is not datetime or t.utcoffset() is None for t in times)
            or type(self.code) is not str
            or not 1 <= len(self.code) <= 50
            or not self.code.isprintable()
            or self.code.strip() != self.code
            or type(self.role) is not str
            or not has_permission(self.role, "hosting.manage")
        ):
            raise ValueError("Invalid capacity or creator evidence")


@dataclass(frozen=True, repr=False)
class SuspendedInventoryV2:
    capacity: CapacityV2
    projects: tuple[SuspendedProjectV1, ...]
    captured: datetime
    operator: UUID

    def validate(self):
        limit = self.capacity
        if type(limit) is not CapacityV2:
            raise ValueError("Reviewed Hosting capacity required")
        limit.validate()
        if (
            type(self.captured) is not datetime
            or self.captured.utcoffset() is None
            or not limit.period_start <= self.captured < limit.period_end
            or type(self.operator) is not UUID
            or not self.operator.int
            or self.operator == limit.creator
            or type(self.projects) is not tuple
            or not 1 <= len(self.projects) <= limit.project_count
        ):
            raise ValueError("Invalid snapshot, operator or project count")
        earliest = max(
            limit.joined,
            limit.period_start,
            limit.plan_updated,
            limit.subscription_updated,
        )
        ids, slugs = set(), set()
        storage = 0
        for project in self.projects:
            if type(project) is not SuspendedProjectV1:
                raise ValueError("Suspended project required")
            project.validate()
            storage += project.storage
            if (
                project.tenant != limit.tenant
                or project.company != self.projects[0].company
                or project.creator != limit.creator
                or project.membership != limit.membership
                or project.key in ids
                or project.slug in slugs
                or project.created < earliest
                or project.updated > self.captured
                or project.memory > limit.memory_mb
                or project.cpu > limit.cpu_millicores
                or project.pids > limit.pids
                or storage > limit.storage_mb
            ):
                raise ValueError("Unapproved owner, project history or allocation")
            ids.add(project.key)
            slugs.add(project.slug)

    def evidence(self):
        def encode(value):
            if isinstance(value, UUID):
                return str(value)
            if isinstance(value, datetime):
                return value.astimezone(timezone.utc).isoformat()
            return value

        return {
            "capacity": {k: encode(v) for k, v in asdict(self.capacity).items()},
            "captured": encode(self.captured),
            "projects": len(self.projects),
            "storage_mb": sum(p.storage for p in self.projects),
        }


def snapshot_inventory(source, approved):
    """Match a separately supplied plan, membership and all tenant project IDs."""
    if type(approved) is not SuspendedInventoryV2:
        raise ValueError("Reviewed v2 inventory required")
    approved.validate()
    limit = approved.capacity
    with _frozen_projects(source, capacity=True) as db:
        require_keys(
            db,
            {"tenant_subscriptions", "billing_plans"},
            {("tenant_subscriptions", ("tenant_id",)), ("billing_plans", ("code",))},
            {
                ("tenant_subscriptions", "tenant_id", "tenants"),
                ("tenant_subscriptions", "plan_id", "billing_plans"),
            },
        )
        rows = db.execute(
            text("""
            SELECT s.tenant_id, s.id, b.id, b.code, b.included_hosted_projects,
                   b.hosting_storage_mb, b.hosting_memory_mb_per_project,
                   b.hosting_cpu_millicores_per_project, b.hosting_pids_per_project,
                   s.current_period_start, s.current_period_end, b.updated_at, s.updated_at,
                   u.id, m.id, m.role::text, m.created_at
            FROM public.tenant_subscriptions s
            JOIN public.billing_plans b ON b.id=s.plan_id
            JOIN public.tenants t ON t.id=s.tenant_id
            JOIN public.tenant_memberships m ON m.tenant_id=t.id
            JOIN public.users u ON u.id=m.user_id
            WHERE s.tenant_id=:tenant AND m.id=:membership
              AND u.created_at <= m.created_at AND t.approved_at <= m.created_at
              AND b.is_active AND NOT b.allow_metered_overages
              AND b.created_at <= b.updated_at AND s.created_at <= s.updated_at
              AND s.status::text='active' AND s.provider='manual'
              AND s.provider_customer_id IS NULL AND s.provider_subscription_id IS NULL
              AND s.base_plan_id IS NULL AND s.pending_plan_id IS NULL
              AND s.pending_plan_effective_at IS NULL AND NOT s.cancel_at_period_end
              AND s.past_due_since IS NULL AND s.grace_ends_at IS NULL
            LIMIT 2
        """),
            dict(tenant=limit.tenant, membership=limit.membership),
        ).all()
        if len(rows) != 1:
            raise ValueError("Missing or ambiguous plan and creator")
        capacity = CapacityV2(*rows[0])
        capacity.validate()
        if capacity != limit:
            raise ValueError("Changed capacity or membership")
        if db.scalar(
            text(
                "SELECT count(*) FROM public.hosting_projects WHERE tenant_id=:tenant"
            ),
            dict(tenant=limit.tenant),
        ) != len(approved.projects):
            raise ValueError("Incomplete project inventory")
        projects = tuple(_read_project(db, project) for project in approved.projects)
        return SuspendedInventoryV2(
            capacity, projects, approved.captured, approved.operator
        )


def stage_inventory(db, batch, approved, *, apply=False, operator=None):
    """Accept an empty tenant or an exact replay. The caller owns the transaction."""
    require_current_target(db)
    if (
        type(approved) is not SuspendedInventoryV2
        or type(batch) is not SuspendedInventoryV2
    ):
        raise ValueError("Only matching v2 inventories are supported")
    approved.validate()
    batch.validate()
    if (
        batch != approved
        or type(apply) is not bool
        or (
            (apply or operator is not None)
            and (type(operator) is not UUID or operator != approved.operator)
        )
    ):
        raise ValueError("Unapproved inventory or operator")
    tenant = batch.capacity.tenant
    count = len(batch.projects)
    storage = sum(project.storage for project in batch.projects)
    with db.begin_nested():
        require_owner_store(db, "hosting", m.Account.__table__, apply=apply)
        require_history_store(
            db,
            m.HostingProject.__table__,
            m.Audit.__table__,
            m.HostingDatabase.__table__,
            m.Source.__table__,
            apply=apply,
        )
        for table in (m.HostingDatabase, m.Source):
            if (
                db.scalar(select(table.id).where(table.tenant_id == tenant).limit(1))
                is not None
            ):
                raise ValueError("Unreviewed Hosting dependencies")
        matched = inserted = 0
        evidence = approved.evidence()
        for project in batch.projects:
            result = _stage_locked(
                db,
                project,
                apply=apply,
                operator=operator,
                capacity=evidence,
                reviewer=approved.operator,
            )
            matched += result["matched"]
            inserted += result["inserted"]
        total = matched + inserted
        if matched not in (0, count) or project_usage(db, tenant, m.HostingProject) != (
            total,
            storage if total else 0,
        ):
            raise ValueError("Unexpected project inventory or metered storage")
        audits = db.scalar(
            select(func.count())
            .select_from(m.Audit)
            .where(
                m.Audit.tenant_id == tenant,
                m.Audit.action.in_((ACTION, INVENTORY_ACTION)),
            )
        )
        if audits != total:
            raise ValueError("Unexpected inventory audit count")
    return dict(
        source=count, matched=matched, inserted=inserted, projected_storage_mb=storage
    )
