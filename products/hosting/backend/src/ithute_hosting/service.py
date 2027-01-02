"""Independent composition. Only tenant-scoped callbacks cross product boundaries."""

import json
import re
from dataclasses import dataclass
from typing import Callable
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select

from .databases import Databases, _safe_git_source
from .metering import database_decision, hosting_usage, plan_meter, project_usage, usage_snapshot
from .projects import Projects, _normalize_hostname
from .storage import (
    HOSTING_RULES_VERSION,
    Account,
    Audit,
    HostingDatabase,
    HostingProject,
    Source,
)


@dataclass(frozen=True)
class Actor:
    id: UUID
    is_platform_owner: bool = False


@dataclass(frozen=True)
class VerifiedDomain:
    tenant_id: UUID
    id: UUID
    ascii_name: str
    verified: bool


@dataclass(frozen=True)
class Package:
    tenant_id: UUID
    id: UUID
    code: str
    name: str
    hosting_enabled: bool
    hosting_memory_mb_per_project: int
    hosting_cpu_millicores_per_project: int
    hosting_pids_per_project: int
    included_hosted_projects: int
    hosting_storage_mb: int
    hosting_database_limit: int
    hosting_database_storage_mb: int
    hosting_source_storage_mb: int
    allow_metered_overages: bool = False
    overage_hosted_project_minor: int = 0
    overage_hosting_storage_gb_minor: int = 0
    overage_database_minor: int = 0
    overage_database_storage_gb_minor: int = 0
    overage_source_storage_gb_minor: int = 0


@dataclass(frozen=True)
class Placement:
    tenant_id: UUID
    id: UUID
    region: str
    score: int


def usage(db, tenant_id):
    return usage_snapshot(db, tenant_id, HostingProject, HostingDatabase, Source)


def project(db, tenant_id, project_id, *, lock=False):
    query = select(HostingProject).where(
        HostingProject.id == project_id, HostingProject.tenant_id == tenant_id
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    row = db.scalar(query)
    if row is None:
        raise HTTPException(404, "Hosted project not found")
    return row


def audit(db, current, action, resource, resource_id, tenant_id, metadata):
    event = Audit(
        tenant_id=tenant_id,
        actor=current.id,
        action=action,
        resource=resource,
        resource_id=UUID(str(resource_id)),
        details=json.dumps(metadata, sort_keys=True),
    )
    db.add(event)
    return event


def database_audit(db, current, tenant_id, action, resource, key, metadata):
    return audit(db, current, action, resource, key, tenant_id, metadata)


def check_source(repository, branch):
    if repository:
        try:
            _safe_git_source(repository, branch)
        except ValueError:
            raise HTTPException(422, "Invalid repository") from None


@dataclass(frozen=True)
class Hosting:
    sessions: Callable
    billing: Callable[[UUID], Package] | None
    resolve_domain: Callable[[UUID, UUID], VerifiedDomain | None] | None
    placement: Callable[..., Placement] | None
    encrypt: Callable[[str], str]

    def _domain(self, db, tenant, key):
        try:
            if self.resolve_domain is None:
                raise OSError("Domain adapter not configured")
            row = self.resolve_domain(tenant, key)
        except OSError:
            raise HTTPException(503, "Hosting domain unavailable",
                                headers={"Cache-Control": "private, no-store"}) from None
        if (
            not isinstance(row, VerifiedDomain)
            or row.tenant_id != tenant
            or row.id != key
        ):
            raise HTTPException(404, "Hosting domain not found in this organization")
        if row.verified is not True:
            raise HTTPException(409, "A verified organization domain is required")
        return row

    def _place(self, db, *, tenant_id, **request):
        try:
            if self.placement is None:
                raise OSError("Placement adapter not configured")
            result = self.placement(tenant_id=tenant_id, **request)
        except OSError:
            raise HTTPException(503, "Hosting placement unavailable",
                                headers={"Cache-Control": "private, no-store"}) from None
        preferred = request.get("preferred_node_id")
        if (
            not isinstance(result, Placement)
            or result.tenant_id != tenant_id
            or (preferred and result.id != preferred)
        ):
            raise HTTPException(409, "No eligible hosting node")
        region = request.get("preferred_region")
        return result, dict(
            infrastructure_server_id=None,
            score=result.score,
            location=dict(
                server_region=result.region,
                region_match=bool(region and result.region == region),
            ),
        )

    def _package(self, tenant):
        try:
            if self.billing is None:
                raise OSError("Package adapter not configured")
            plan = self.billing(tenant)
        except OSError:
            raise HTTPException(503, "Hosting package unavailable",
                                headers={"Cache-Control": "private, no-store"}) from None
        if not isinstance(plan, Package) or plan.tenant_id != tenant:
            raise HTTPException(503, "Hosting package unavailable",
                                headers={"Cache-Control": "private, no-store"})
        if plan.hosting_enabled is not True:
            raise HTTPException(402, "Organization subscription does not allow hosting")
        return plan

    @staticmethod
    def _local_only(*args, **kwargs):
        raise RuntimeError("External infrastructure allocation is disabled")

    @staticmethod
    def _within_plan(db, tenant, plan, *, additional_projects, requested_storage_bytes):
        count, mb = project_usage(db, tenant, HostingProject)
        count_ok = count + additional_projects <= plan.included_hosted_projects
        storage_ok = (
            mb * 1024 * 1024 + requested_storage_bytes
            <= plan.hosting_storage_mb * 1024 * 1024
        )
        within = plan.included_hosted_projects > 0 and count_ok and storage_ok
        priced = (
            plan.allow_metered_overages
            and (count_ok or plan.overage_hosted_project_minor > 0)
            and (storage_ok or plan.overage_hosting_storage_gb_minor > 0)
        )
        return within or priced

    def check_configuration(self, db, tenant, row):
        """Recheck existing placement and current rights without allocating anything."""
        if row.tenant_id != tenant or not row.node_id:
            raise HTTPException(409, "Project unavailable")
        plan = self._package(tenant)
        # Metering already includes the suspended project and its storage.
        if (
            row.memory_mb > plan.hosting_memory_mb_per_project
            or row.cpu_millicores > plan.hosting_cpu_millicores_per_project
            or row.pid_limit > plan.hosting_pids_per_project
            or not self._within_plan(
                db, tenant, plan, additional_projects=0, requested_storage_bytes=0
            )
        ):
            raise HTTPException(402, "Project exceeds current hosting package")
        if row.domain_id:
            domain = self._domain(db, tenant, row.domain_id)
            zone = _normalize_hostname(domain.ascii_name)
            if row.hostname and (
                row.hostname == zone or row.hostname.endswith("." + zone)
            ):
                return
        elif not row.hostname:
            return
        raise HTTPException(409, "Project hostname no longer matches its domain")

    def _check_update(self, db, tenant, row, changes):
        # Suspended imports stay frozen until placement is independently established.
        if row.status == "suspended" and not row.node_id:
            raise HTTPException(409, "Unassigned suspended project")
        if changes.get("status") == "configured":
            self.check_configuration(db, tenant, row)

    def projects(self):
        def subscription(db, tenant):
            return None, self._package(tenant)

        def entitlement(db, tenant, plan, *, requested_storage_bytes):
            return {
                "allowed": self._within_plan(
                    db,
                    tenant,
                    plan,
                    additional_projects=1,
                    requested_storage_bytes=requested_storage_bytes,
                ),
                "reason": "project count or storage exceeds plan",
            }

        return Projects(
            HostingProject,
            HOSTING_RULES_VERSION,
            subscription,
            entitlement,
            self._domain,
            self._place,
            self._local_only,
            audit,
            validate_update=self._check_update,
        )

    def databases(self):
        def allowed(db, tenant, mb):
            plan = self._package(tenant)
            reading = hosting_usage(db, tenant, HostingDatabase, Source, exclude_cancelled=True)
            return database_decision(plan_meter(reading, plan, "active"), mb)

        def assigned_project(db, tenant, key):
            row = project(db, tenant, key, lock=True)
            if row.status != "configured" or not row.node_id:
                raise HTTPException(409, "Project unavailable")
            return row

        def protected(password):
            result = self.encrypt(password)
            if not result or result == password:
                raise HTTPException(503, "Credential storage unavailable")
            return result

        return Databases(
            HostingDatabase,
            allowed,
            assigned_project,
            self._place,
            protected,
            self._local_only,
            database_audit,
        )


def cancellation_status(db, tenant, actor, key):
    """Read the requester's local evidence without calling a placement or plan service."""
    row = db.scalar(
        select(HostingDatabase)
        .where(
            HostingDatabase.tenant_id == tenant,
            HostingDatabase.id == key,
            HostingDatabase.created_by_user_id == actor.id,
        )
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise HTTPException(404, "Unknown reservation")
    if (
        row.operation != "provision"
        or row.node_id is None
        or row.storage_mb <= 0
        or row.status not in ("queued", "cancelled")
        or row.claimed_at is not None
        or row.internal_host is not None
        or row.failure_message is not None
    ):
        raise HTTPException(409, "Reservation requires reconciliation")
    _check_provision_history(db, row, outcome=None)
    return {
        "id": row.id,
        "tenant_id": tenant,
        "node_id": row.node_id,
        "project_id": row.project_id,
        "engine": row.engine,
        "database_name": row.database_name,
        "storage_mb": row.storage_mb,
        "status": row.status,
    }


def reservation_status(db, tenant, actor, intent):
    """Read-only reconciliation for one canonical review, including a lost reply.

    The name/engine is unique within the tenant and remains reserved after
    cancellation. A match is an existing exact reservation, not proof a
    particular HTTP response reached the requester. Never reissue credentials.
    """
    row = db.scalar(
        select(HostingDatabase)
        .where(
            HostingDatabase.tenant_id == tenant,
            HostingDatabase.created_by_user_id == actor.id,
            HostingDatabase.engine == intent.engine,
            HostingDatabase.database_name == intent.name,
        )
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise HTTPException(404, "Unknown reservation")
    if (
        row.storage_mb != intent.storage_mb
        or row.project_id != intent.project_id
        or row.engine_version is not None
    ):
        raise HTTPException(409, "Reservation differs from your review")
    return cancellation_status(db, tenant, actor, row.id)


def cancel_reservation(db, tenant, actor, change):
    """Cancel a local, unclaimed initial request under the account and row locks."""
    row = db.scalar(
        select(HostingDatabase)
        .where(HostingDatabase.tenant_id == tenant, HostingDatabase.id == change.id,
               HostingDatabase.created_by_user_id == actor.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise HTTPException(404, "Unknown reservation")
    if (row.operation != "provision" or row.status != "queued"
            or row.claimed_at is not None or row.completed_at is not None
            or row.internal_host is not None or row.pending_encrypted_password is not None
            or row.failure_message is not None
            or any(getattr(row, key) != value for key, value in change.model_dump().items())):
        raise HTTPException(409, "Reservation no longer available")
    completed = _check_provision_history(db, row, outcome=None)
    row.status = "cancelled"
    row.completed_at = completed
    event = database_audit(
        db, actor, tenant, "hosting.database.cancelled", "hosting_database",
        row.id, {"storage_mb": row.storage_mb, "engine": row.engine},
    )
    event.recorded_at = completed
    db.flush()
    return {"id": row.id, "tenant_id": tenant, "status": row.status,
            "database_name": row.database_name, "storage_mb": row.storage_mb}


@dataclass(frozen=True)
class ProvisionReceipt:
    tenant_id: UUID
    database_id: UUID
    project_id: UUID | None
    node_id: UUID
    engine: str
    name: str
    ready: bool
    hostname: str | None = None


def _check_provision_history(db, row, outcome):
    """Verify the creation audit and placement before releasing or consuming quota.

    Cancellation has no provision outcome. A write requires an unclaimed queue
    entry. A read can also verify both events after cancellation. Both require
    exact current placement, including on older projects.
    """
    conflict = HTTPException(409, "Reservation history requires reconciliation")
    events = db.scalars(
        select(Audit)
        .where(
            Audit.tenant_id == row.tenant_id,
            Audit.resource == "hosting_database",
            Audit.resource_id == row.id,
        )
        .limit(3)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    created = [event for event in events if event.action == "hosting.database.create"]
    # PostgreSQL transaction time can predate the row we waited to lock.
    # Capture one instant under lock for validation, completion and its audit.
    postgres = db.get_bind().dialect.name == "postgresql"
    observed = db.scalar(select(func.clock_timestamp() if postgres else func.now()))
    if (
        len(created) != 1
        or created[0].actor != row.created_by_user_id
        or not row.created_at <= created[0].recorded_at <= observed
        or (row.claimed_at is not None
            and not created[0].recorded_at <= row.claimed_at <= observed)
    ):
        raise conflict

    def unique_fields(pairs):
        values = dict(pairs)
        if len(values) != len(pairs):
            raise ValueError("Duplicate audit field")
        return values

    try:
        details = json.loads(created[0].details, object_pairs_hook=unique_fields)
    except (ValueError, TypeError, RecursionError):
        raise conflict from None
    if not isinstance(details, dict) or any(
        field not in details
        or type(details[field]) is not type(value)
        or details[field] != value
        for field, value in {
            "node_id": str(row.node_id),
            "project_id": str(row.project_id) if row.project_id else None,
            "engine": row.engine,
            "database_name": row.database_name,
            "storage_mb": row.storage_mb,
        }.items()
    ):
        raise conflict
    if row.project_id is not None:
        placement = db.execute(
            select(HostingProject.node_id)
            .where(
                HostingProject.id == row.project_id,
                HostingProject.tenant_id == row.tenant_id,
            )
            .with_for_update()
        ).one_or_none()
        # Automatic placement may originally have had no project node.
        if placement is None or (
            placement.node_id != row.node_id
            and (
                outcome is None
                or placement.node_id is not None
                or details.get("placement_mode") != "automatic"
            )
        ):
            raise HTTPException(409, "Project placement changed")
    if row.pending_encrypted_password is not None:
        raise conflict
    if row.status == "queued":
        if len(events) != 1 or any(
            value is not None
            for value in (row.completed_at, row.internal_host, row.failure_message)
        ):
            raise conflict
        return observed
    if outcome is None:
        cancelled = [e for e in events if e.action == "hosting.database.cancelled"]
        if (
            row.status != "cancelled"
            or len(events) != 2
            or len(cancelled) != 1
            or cancelled[0].actor != row.created_by_user_id
            or row.completed_at is None
            or not created[0].recorded_at <= row.completed_at <= observed
            or cancelled[0].recorded_at != row.completed_at
            or cancelled[0].details != json.dumps(
                {"storage_mb": row.storage_mb, "engine": row.engine}, sort_keys=True
            )
        ):
            raise conflict
        return observed
    results = [
        event for event in events if event.action == "hosting.database." + outcome
    ]
    earliest = row.claimed_at or created[0].recorded_at
    failure = "Provisioning failed" if outcome == "failed" else None
    if (
        len(events) != 2
        or len(results) != 1
        or results[0].details != json.dumps({"node_id": str(row.node_id)})
        or row.completed_at is None
        or not earliest <= row.completed_at <= observed
        or not earliest <= results[0].recorded_at <= observed
        or row.failure_message != failure
    ):
        raise conflict
    return observed


def reconcile_provision(db, tenant, actor, receipt: ProvisionReceipt):
    """Record a verified initial provision receipt in the caller's transaction."""
    if (
        receipt.tenant_id != tenant
        or db.scalar(
            select(Account.tenant_id)
            .where(Account.tenant_id == tenant)
            .with_for_update()
        )
        != tenant
    ):
        raise HTTPException(404, "Unknown hosting database")
    row = db.scalar(
        select(HostingDatabase)
        .where(
            HostingDatabase.tenant_id == tenant,
            HostingDatabase.id == receipt.database_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise HTTPException(404, "Unknown hosting database")
    if (
        row.operation != "provision"
        or not receipt.node_id
        or row.node_id != receipt.node_id
        or row.project_id != receipt.project_id
        or row.engine != receipt.engine
        or row.database_name != receipt.name
    ):
        raise HTTPException(409, "Provision scope changed")
    host = receipt.hostname
    if (
        type(receipt.ready) is not bool
        or (
            receipt.ready
            and (
                not isinstance(host, str)
                or len(host) > 253
                or not all(
                    re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                    for part in host.split(".")
                )
            )
        )
        or (not receipt.ready and host is not None)
    ):
        raise HTTPException(422, "Invalid provision receipt")
    outcome = "ready" if receipt.ready else "failed"
    if row.status != "queued" and (row.status != outcome or row.internal_host != host):
        raise HTTPException(409, "Provision outcome already recorded")
    completed = _check_provision_history(db, row, outcome)
    if row.status == outcome:
        return outcome
    row.status = outcome
    row.internal_host = host
    row.completed_at = completed
    row.failure_message = None if receipt.ready else "Provisioning failed"
    event = database_audit(
        db,
        actor,
        tenant,
        "hosting.database." + outcome,
        "hosting_database",
        row.id,
        {"node_id": str(receipt.node_id)},
    )
    event.recorded_at = completed
    db.flush()
    return outcome
