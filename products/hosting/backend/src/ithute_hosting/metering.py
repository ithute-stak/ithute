from uuid import UUID

from sqlalchemy import func, select, true
from sqlalchemy.orm import Session

_ACTIVE_SOURCE_STATUSES = {"uploading", "ready", "building"}


def _effective_limits(plan) -> dict[str, int]:
    projects = int(plan.included_hosted_projects or 0)
    if projects <= 0:
        return {
            "database_count": 0,
            "database_storage_bytes": 0,
            "source_storage_bytes": 0,
        }
    database_limit = int(plan.hosting_database_limit or max(1, projects * 2))
    database_storage_mb = int(
        plan.hosting_database_storage_mb or plan.hosting_storage_mb or 0
    )
    source_storage_mb = int(
        plan.hosting_source_storage_mb or plan.hosting_storage_mb or 0
    )
    return {
        "database_count": max(0, database_limit),
        "database_storage_bytes": max(0, database_storage_mb) * 1024 * 1024,
        "source_storage_bytes": max(0, source_storage_mb) * 1024 * 1024,
    }


def _project_totals(tenant_id, project):
    return select(
        func.count(project.id).label("projects"),
        func.coalesce(func.sum(project.storage_mb), 0).label("project_mb"),
    ).where(project.tenant_id == tenant_id)


def _resource_totals(tenant_id, database, source, *, exclude_cancelled):
    # Keep legacy adapters unchanged. Only the standalone queue supports cancellation.
    billable = [database.tenant_id == tenant_id]
    if exclude_cancelled:
        billable.append(database.status != "cancelled")
    active_bytes = (
        select(func.coalesce(func.sum(source.size_bytes), 0))
        .where(
            source.tenant_id == tenant_id,
            source.source_type == "zip",
            source.status.in_(_ACTIVE_SOURCE_STATUSES),
        )
        .scalar_subquery()
    )
    return select(
        func.count(database.id).label("databases"),
        func.coalesce(func.sum(database.storage_mb), 0).label("database_mb"),
        active_bytes.label("source_bytes"),
    ).where(*billable)


def hosting_usage(
    db: Session, tenant_id: UUID, HostingDatabase, HostingSource, *, exclude_cancelled=False
) -> dict[str, int]:
    totals = _resource_totals(
        tenant_id, HostingDatabase, HostingSource, exclude_cancelled=exclude_cancelled
    )
    row = db.execute(totals).one()
    return {
        "database_count": int(row.databases),
        "database_storage_bytes": int(row.database_mb) * 1024**2,
        "source_storage_bytes": int(row.source_bytes),
    }


def usage_snapshot(db, tenant_id, project, database, source):
    """Each aggregate returns one row, even if the tenant has no resources."""
    projects = _project_totals(tenant_id, project).subquery()
    resources = _resource_totals(
        tenant_id, database, source, exclude_cancelled=True
    ).subquery()
    # One statement keeps counts and storage on the same committed snapshot.
    # Joining only totals avoids multiplying projects by reservations.
    statement = select(projects, resources).select_from(projects.join(resources, true()))
    row = db.execute(statement).one()
    return {
        "hosted_projects": int(row.projects),
        "hosting_storage_bytes": int(row.project_mb) * 1024**2,
        "hosting_database_count": int(row.databases),
        "hosting_database_storage_bytes": int(row.database_mb) * 1024**2,
        "hosting_source_storage_bytes": int(row.source_bytes),
    }


def plan_meter(usage, plan, status):
    return {
        "usage": usage,
        "limits": _effective_limits(plan),
        "subscription_status": status,
        "plan": {
            "id": str(plan.id),
            "code": plan.code,
            "name": plan.name,
            "allow_metered_overages": bool(plan.allow_metered_overages),
            "overage_database_minor": int(plan.overage_database_minor or 0),
            "overage_database_storage_gb_minor": int(
                plan.overage_database_storage_gb_minor or 0
            ),
            "overage_source_storage_gb_minor": int(
                plan.overage_source_storage_gb_minor or 0
            ),
        },
    }


def database_decision(meter, requested_storage_mb):
    limits = meter.get("limits")
    if limits is None:
        return False, "Organization has no active hosting package", meter
    usage = meter["usage"]
    requested_bytes = int(requested_storage_mb) * 1024 * 1024
    count_over = usage["database_count"] + 1 > limits["database_count"]
    storage_over = (
        usage["database_storage_bytes"] + requested_bytes
        > limits["database_storage_bytes"]
    )
    if not count_over and not storage_over:
        return True, "within plan", meter

    plan = meter.get("plan") or {}
    metered = bool(plan.get("allow_metered_overages"))
    count_priced = not count_over or int(plan.get("overage_database_minor") or 0) > 0
    storage_priced = (
        not storage_over or int(plan.get("overage_database_storage_gb_minor") or 0) > 0
    )
    if metered and count_priced and storage_priced:
        return True, "metered overage", meter
    if count_over:
        return False, "Hosted database count limit reached", meter
    return False, "Hosted database storage limit reached", meter


def source_decision(meter, requested_bytes):
    limits = meter.get("limits")
    if limits is None:
        return False, "Organization has no active hosting package", meter
    usage = meter["usage"]
    over = (
        usage["source_storage_bytes"] + int(requested_bytes)
        > limits["source_storage_bytes"]
    )
    if not over:
        return True, "within plan", meter

    plan = meter.get("plan") or {}
    if (
        bool(plan.get("allow_metered_overages"))
        and int(plan.get("overage_source_storage_gb_minor") or 0) > 0
    ):
        return True, "metered overage", meter
    return False, "Hosted source storage limit reached", meter


def project_usage(db, tenant_id, HostingProject):
    row = db.execute(_project_totals(tenant_id, HostingProject)).one()
    return int(row.projects), int(row.project_mb)
