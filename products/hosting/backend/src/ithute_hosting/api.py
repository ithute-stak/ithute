from uuid import UUID

from fastapi import Depends, HTTPException, Response
from ithute_shared import ProductSession
from pydantic import BaseModel, Field
from sqlalchemy import select

from .databases import HostingDatabaseCreate, _db_out
from .deployments import _validate_image_ref, _validate_source_commit
from .projects import HostingProjectCreate, HostingProjectUpdate
from .service import (
    Actor,
    cancel_reservation,
    cancellation_status,
    check_source,
    project,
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


class DeploymentPreview(BaseModel):
    image_ref: str = Field(max_length=500)
    source_commit: str | None = Field(default=None, max_length=64)


def install(app, access, service):
    prefix = "/api/v1/hosting/tenants/{tenant_id}"

    def scoped(permission, *, require_read=False):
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
                if permission == "hosting.manage":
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

    @app.post(prefix + "/databases", status_code=201)
    def reserve(payload: HostingDatabaseCreate, scope=manage):
        db, tenant, actor = scope
        return service.databases().create(db, tenant, payload, actor)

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
