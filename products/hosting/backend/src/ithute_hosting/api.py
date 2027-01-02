from uuid import UUID

from fastapi import Depends, HTTPException, Query, Response
from ithute_shared import ProductSession
from pydantic import BaseModel, Field, UUID4
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .databases import HostingDatabaseCreate, _db_out
from .deployments import _validate_image_ref, _validate_source_commit
from .projects import HostingProjectCreate, HostingProjectUpdate
from . import project_status
from .project_status_contract import Status, StatusReview
from .service import (
    Actor,
    cancel_reservation,
    cancellation_status,
    check_source,
    project,
    reservation_status,
    usage,
)
from .storage import Account, HostingDatabase


class ReservationReview(BaseModel, extra="forbid"):
    id: UUID
    node_id: UUID
    project_id: UUID | None
    engine: str = Field(min_length=1, max_length=24)
    database_name: str = Field(min_length=1, max_length=63)
    storage_mb: int = Field(strict=True, gt=0)


class ReservationIntent(BaseModel, extra="forbid"):
    """Canonical, client-reviewed v1 local reservation; no manual node override."""

    name: str = Field(pattern=r"^[a-z][a-z0-9_]{1,47}$")
    engine: str = Field(pattern=r"^(postgresql|mysql)$")
    storage_mb: int = Field(strict=True, ge=128, le=102400)
    project_id: UUID | None = None


class DeploymentPreview(BaseModel):
    image_ref: str = Field(max_length=500)
    source_commit: str | None = Field(default=None, max_length=64)


def install(app, access, service):
    prefix = "/api/v1/hosting/tenants/{tenant_id}"

    def scoped(permission, *, require_read=False, lock=None):
        def session(
            response: Response,
            grant: ProductSession = Depends(access.require(permission)),
        ):
            response.headers["Cache-Control"] = "private, no-store"
            if require_read and (
                "hosting.read" not in grant.permissions
                or (
                    access.licenses is not None
                    and not access.licenses.permits(grant.tenant, "hosting.read")
                )
            ):
                raise HTTPException(403, "Hosting read access required")
            try:
                tenant = UUID(grant.tenant)
                actor = Actor(UUID(grant.subject))
            except ValueError:
                raise HTTPException(403, "Invalid hosting identity") from None
            with service.sessions() as db:
                stmt = select(Account).where(Account.tenant_id == tenant)
                if (permission == "hosting.manage" if lock is None else lock):
                    stmt = stmt.with_for_update()
                if db.scalar(stmt) is None:
                    raise HTTPException(403, "No hosting account")
                yield db, tenant, actor

        return Depends(session)

    read = scoped("hosting.read")
    manage = scoped("hosting.manage")

    @app.get(prefix + "/usage")
    def metering(scope=read):
        return usage(*scope[:2])

    @app.get(prefix + "/projects")
    def listing(scope=read):
        return service.projects().listing(*scope[:2])

    @app.post(prefix + "/projects", status_code=201)
    def create(payload: HostingProjectCreate, scope=manage):
        db, tenant, actor = scope
        check_source(payload.source_repository, payload.source_branch)
        return service.projects().create(db, tenant, payload, actor)

    @app.patch(prefix + "/projects/{key}")
    def update(key: UUID, payload: HostingProjectUpdate, scope=manage):
        db, tenant, actor = scope
        row = project(db, tenant, key, lock=True)
        values = payload.model_dump(exclude_unset=True)
        if any(
            value is None and k != "source_repository" for k, value in values.items()
        ):
            raise HTTPException(422, "Missing setting")
        check_source(
            values.get("source_repository", row.source_repository),
            values.get("source_branch", row.source_branch),
        )
        return service.projects().update(db, tenant, key, payload, actor)

    @app.get(prefix + "/projects/status-review")
    def review_project_status(
        project_id: UUID, target_status: Status,
        scope=scoped("hosting.manage", require_read=True, lock=False),
    ):
        return project_status.review(service, *scope, project_id, target_status)

    @app.post(prefix + "/projects/status-change")
    def change_project_status(
        payload: StatusReview,
        scope=scoped("hosting.manage", require_read=True),
    ):
        return project_status.change(service, *scope, payload)

    @app.get(prefix + "/projects/status-receipt")
    def project_status_receipt(
        request_id: UUID4,
        scope=scoped("hosting.manage", require_read=True, lock=False),
    ):
        return project_status.receipt(*scope, request_id)

    @app.post(prefix + "/databases", status_code=201)
    def reserve(payload: HostingDatabaseCreate, scope=manage):
        db, tenant, actor = scope
        return service.databases().create(db, tenant, payload, actor)

    @app.post(prefix + "/databases/reservations")
    def reserve_reviewed(payload: ReservationIntent, scope=scoped("hosting.manage", require_read=True)):
        # Preserve the legacy 201 API and its one-time credential contract; this
        # standalone, reviewed workflow returns an exact 200 receipt.
        db, tenant, actor = scope
        try:
            result = service.databases().create(
                db, tenant, HostingDatabaseCreate(**payload.model_dump()), actor
            )
        except IntegrityError:
            # Do not expose database details or imply a retry is safe.
            # Flush/commit failures rewind the entire reservation and audit.
            db.rollback()
            raise HTTPException(409, "Reservation could not be confirmed; check its receipt") from None
        return {
            key: result[key] for key in (
                "id", "tenant_id", "node_id", "project_id", "engine", "database_name",
                "storage_mb", "status", "username", "password", "credential_warning",
            )
        }

    @app.get(prefix + "/databases/reservations/receipt")
    def reserve_receipt(
        name: str = Query(pattern=r"^[a-z][a-z0-9_]{1,47}$"),
        engine: str = Query(pattern=r"^(postgresql|mysql)$"),
        storage_mb: int = Query(ge=128, le=102400),
        project_id: UUID | None = None,
        scope=scoped("hosting.manage", require_read=True),
    ):
        # A receipt only compares the review to local immutable identity and
        # audit; it never requests placement, package or credentials again.
        return reservation_status(*scope, ReservationIntent(
            name=name, engine=engine, storage_mb=storage_mb, project_id=project_id
        ))

    @app.post(prefix + "/databases/cancel")
    def cancel(payload: ReservationReview, scope=manage):
        db, tenant, actor = scope
        service._package(tenant)
        result = cancel_reservation(db, tenant, actor, payload)
        db.commit()
        return result

    @app.get(prefix + "/databases/cancel/status")
    def receipt(id: UUID, scope=scoped("hosting.manage", require_read=True)):
        return cancellation_status(*scope, id)

    @app.get(prefix + "/databases")
    def databases(scope=read):
        db, tenant, _ = scope
        return {
            "items": [
                _db_out(row)
                for row in db.scalars(
                    select(HostingDatabase).where(HostingDatabase.tenant_id == tenant)
                )
            ]
        }

    @app.post(prefix + "/projects/{key}/deployment-preview")
    def preview(key: UUID, payload: DeploymentPreview, scope=manage):
        db, tenant, _ = scope
        row = project(db, tenant, key, lock=True)
        if row.status != "configured":
            raise HTTPException(409, "Project unavailable")
        service.check_configuration(db, tenant, row)
        image, digest = _validate_image_ref(payload.image_ref)
        return dict(
            project_id=key,
            image_ref=image,
            image_digest=digest,
            source_commit=_validate_source_commit(payload.source_commit),
            preview_only=True,
        )
