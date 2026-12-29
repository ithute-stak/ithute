from datetime import date
from typing import Literal
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from ithute_shared import ProductSession
from ithute_document_engine import archive, documents, reports
from .storage import Owner, Status


class DeliveryDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    revision: int = Field(strict=True, ge=1, lt=2147483647)
    detail: documents.Label


class QuotationDeadline(DeliveryDetail):
    kind: Literal["quotation"]
    reference: str = Field(min_length=1, max_length=24)
    previous: documents.Label


def install(app, access, service):
    prefix = "/api/v1/business_documents/tenants/{tenant_id}"
    store = service.store

    def scoped(permission):
        def session(
            response: Response,
            grant: ProductSession = Depends(access.require(permission)),
        ):
            response.headers["Cache-Control"] = "private, no-store"
            try:
                tenant = UUID(grant.tenant)
            except ValueError:
                raise HTTPException(403, "Invalid tenant") from None
            with service.sessions() as db:
                owner = db.scalar(
                    select(Owner)
                    .where(
                        Owner.tenant_id == tenant,
                        Owner.subject == grant.subject,
                        Owner.status == Status.active,
                    )
                    .with_for_update(read=True)
                )
                if owner is None:
                    raise HTTPException(403, "An active document owner is required")
                yield db, owner

        return Depends(session)

    read = scoped("documents.read")
    write = scoped("documents.write")

    @app.get(prefix + "/documents")
    def listing(offset: int = Query(0, ge=0), scope=read):
        db, owner = scope
        return store.listing(db, owner.id, "document", offset)

    @app.get(prefix + "/documents/{key}")
    def get(key: UUID, scope=read):
        db, owner = scope
        item = store.read(db, owner.id, key)
        if not isinstance(item["data"], documents.Document):
            raise HTTPException(404, "Document unavailable")
        return item

    @app.post(prefix + "/documents")
    def save(request: archive.Save, scope=write):
        db, owner = scope
        if not isinstance(request.data, documents.Document):
            raise HTTPException(422, "Expected a business document")
        try:
            return store.save(db, owner.id, request)
        except (httpx.HTTPError, RuntimeError):
            raise HTTPException(503, "Cannot verify document totals") from None
        except ValueError:
            raise HTTPException(422, "Check document values") from None

    @app.post(prefix + "/delivery-detail")
    def edit_delivery(change: DeliveryDetail, scope=write):
        db, owner = scope
        item = get(change.id, scope)
        document = item["data"]
        if document.kind != "delivery" or item["tracked"]:
            raise HTTPException(409, "Only delivery notes can be edited here")
        if item["revision"] != change.revision:
            raise HTTPException(409, "Reopen this note before editing")
        if document.detail == change.detail:
            return {"id": change.id, "revision": change.revision}
        # The archive checks ownership and revision again under the write lock.
        updated = document.model_copy(update={"detail": change.detail})
        return save(
            archive.Save(id=change.id, revision=change.revision, data=updated), scope
        )

    @app.post(prefix + "/document-detail")
    def edit_detail(
        change: QuotationDeadline | DeliveryDetail,
        scope=write,
        reader: ProductSession = Depends(access.require("documents.read")),
    ):
        if reader.subject != scope[1].subject:
            raise HTTPException(403, "Document owner mismatch")
        if not isinstance(change, QuotationDeadline):
            return edit_delivery(change, scope)
        item = get(change.id, scope)
        document = item["data"]
        if (
            document.kind != "quotation"
            or item["tracked"]
            or item["revision"] != change.revision
            or document.detail != change.previous
            or document.reference != change.reference
        ):
            raise HTTPException(409, "Reopen the quotation before editing")
        try:
            deadline = date.fromisoformat(change.detail)
        except ValueError:
            raise HTTPException(422, "Invalid quotation deadline") from None
        if (
            deadline.isoformat() != change.detail
            or deadline < document.issued
            or change.detail == change.previous
        ):
            raise HTTPException(422, "Choose a new date on or after issue")
        updated = document.model_copy(update={"detail": change.detail})
        result = save(
            archive.Save(id=change.id, revision=change.revision, data=updated), scope
        )
        return {**result, "reference": document.reference, "detail": change.detail}

    @app.post(prefix + "/preview")
    def preview(document: documents.Document, scope=write):
        db, owner = scope
        if not document.reference:
            document.reference = store.next_reference(db, owner.id, document)
        try:
            result = service.render(document, owner.address, draft=True)
        except (httpx.HTTPError, RuntimeError):
            raise HTTPException(503, "Cannot verify document totals") from None
        except ValueError:
            raise HTTPException(422, "Check document values") from None
        db.commit()
        return {**result, "reference": document.reference}

    @app.get(prefix + "/documents/{key}/pdf")
    def pdf(key: UUID, scope=read):
        db, owner = scope
        document = get(key, scope)["data"]
        try:
            return service.render(document, owner.address)
        except (httpx.HTTPError, RuntimeError):
            raise HTTPException(503, "Cannot verify document totals") from None

    @app.post(prefix + "/reports")
    def report(selection: reports.Selection, scope=read):
        db, owner = scope
        return service.reports.generate(db, owner.id, selection)
