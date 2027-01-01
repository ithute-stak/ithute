"""Reviewed local project status changes; never dispatch a workload.

Receipt references are audit primary keys. The original review, status change
and audit commit atomically; reading a receipt does not call any provider.
"""
from datetime import datetime, timezone
import json
from uuid import uuid4

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from .project_status_contract import StatusReview
from .service import project
from .storage import Audit, HOSTING_RULES_VERSION


RESOURCE = "hosting_project"
ACTION = "hosting.project.status.reviewed"

def error(status, detail):
    return HTTPException(status, detail, headers={"Cache-Control": "private, no-store"})


def _history(db, row):
    return select(Audit).where(
        Audit.tenant_id == row.tenant_id,
        Audit.resource == RESOURCE,
        Audit.resource_id == row.id,
    )


def _timestamp(value):
    # SQL functions produce UTC timestamps; SQLite's local unit-fixture
    # driver drops timezone information while PostgreSQL preserves it.
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate audit field")
        result[key] = value
    return result


def _details(event):
    try:
        value = json.loads(event.details, object_pairs_hook=_unique_fields)
    except (ValueError, TypeError):
        raise error(409, "Project history requires independent review") from None
    if not isinstance(value, dict):
        raise error(409, "Project history requires independent review")
    return value


def _creation(db, row):
    events = db.scalars(_history(db, row).where(Audit.action == "hosting.project.create")).all()
    # Imported/suspended records with missing or independently unapproved
    # placement/creator evidence remain outside this reviewed workflow.
    if (len(events) != 1 or events[0].actor != row.created_by_user_id
            or row.rules_accepted_by_user_id != row.created_by_user_id
            or not row.node_id or row.rules_version != HOSTING_RULES_VERSION):
        raise error(409, "Project history requires independent review")
    details = _details(events[0])
    expected = dict(node_id=str(row.node_id), runtime=row.runtime,
                    storage_mb=row.storage_mb, memory_mb=row.memory_mb,
                    cpu_millicores=row.cpu_millicores, rules_version=row.rules_version)
    if any(type(details.get(k)) is not type(v) or details[k] != v for k, v in expected.items()):
        raise error(409, "Project history requires independent review")
    return db.scalar(select(func.count()).select_from(_history(db, row).subquery()))


def _snapshot(db, row, actor, target, request_id):
    try:
        return StatusReview(
            request_id=request_id, project_id=row.id, tenant_id=row.tenant_id,
            actor_id=actor.id, node_id=row.node_id, domain_id=row.domain_id, name=row.name, slug=row.slug,
            runtime=row.runtime, hostname=row.hostname, storage_mb=row.storage_mb,
            memory_mb=row.memory_mb, cpu_millicores=row.cpu_millicores,
            pid_limit=row.pid_limit, status=row.status, target_status=target,
            updated_at=_timestamp(row.updated_at), history_count=_creation(db, row),
        )
    except (ValidationError, AttributeError):
        raise error(409, "Project history requires independent review") from None


def _eligible(service, db, tenant, row, target):
    if row.status == target:
        raise error(409, "Project is already in the requested state")
    # Same guard as the existing project update: suspension of a placed
    # project must remain possible during billing/domain outage, while
    # resumption revalidates all current rights without allocating resources.
    service._check_update(db, tenant, row, {"status": target})


def review(service, db, tenant, actor, project_id, target):
    row = project(db, tenant, project_id)
    result = _snapshot(db, row, actor, target, uuid4())
    _eligible(service, db, tenant, row, target)
    return result.model_dump(mode="json")


def change(service, db, tenant, actor, expected):
    if expected.tenant_id != tenant or expected.actor_id != actor.id:
        raise error(403, "Reviewed project scope does not match")
    # The manage dependency holds the tenant account lock; the project
    # lock also serializes concurrent callers of the legacy update API.
    row = project(db, tenant, expected.project_id, lock=True)
    actual = _snapshot(db, row, actor, expected.target_status, expected.request_id)
    if actual != expected:
        raise error(409, "Project changed; review its current status")
    _eligible(service, db, tenant, row, expected.target_status)
    try:
        row.status = expected.target_status
        db.flush()
        db.refresh(row)
        receipt = dict(review=expected.model_dump(mode="json"), status=row.status,
                       updated_at=_timestamp(row.updated_at))
        db.add(Audit(id=expected.request_id, tenant_id=tenant, actor=actor.id,
                     resource=RESOURCE, resource_id=row.id, action=ACTION,
                     details=json.dumps(receipt, sort_keys=True)))
        db.flush()
        db.commit()
    except IntegrityError:
        db.rollback()
        raise error(409, "Status change unconfirmed; check the receipt") from None
    except SQLAlchemyError:
        db.rollback()
        raise error(503, "Status change unconfirmed; check the receipt") from None
    return receipt


def receipt(db, tenant, actor, request_id):
    # One actor-bound lookup; unknown, foreign and other-actor references
    # are indistinguishable. A receipt never reevaluates a provider.
    event = db.scalar(select(Audit).where(
        Audit.id == request_id, Audit.tenant_id == tenant, Audit.actor == actor.id,
        Audit.action == ACTION, Audit.resource == RESOURCE,
    ))
    if event is None:
        raise error(404, "Unknown project status receipt")
    details = _details(event)
    try:
        expected = StatusReview.model_validate(details["review"])
        completed_at = datetime.fromisoformat(details["updated_at"])
        if (set(details) != {"review", "status", "updated_at"}
                or expected.request_id != event.id or expected.project_id != event.resource_id
                or expected.actor_id != actor.id or expected.tenant_id != tenant
                or expected.status == expected.target_status
                or details["status"] != expected.target_status
                or completed_at.tzinfo is None):
            raise ValueError("Invalid receipt")
    except (KeyError, ValueError, TypeError):
        raise error(409, "Project history requires independent review") from None
    row = project(db, tenant, expected.project_id)
    current = _snapshot(db, row, actor, expected.target_status, request_id)
    # Do not attest changed/reverted projects. The receipt is the exact,
    # current persisted outcome, not a stale historical success.
    if current.model_dump(mode="json") != expected.model_copy(update={
        "status": expected.target_status, "updated_at": details["updated_at"],
        "history_count": expected.history_count + 1,
    }).model_dump(mode="json"):
        raise error(409, "Project changed since this receipt; independent review required")
    return details
