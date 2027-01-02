"""Standalone quotation review and exact, read-only uncertainty recovery.

A quotation is a priced offer only; there is no invoice tracking, payment,
ledger posting, dispatch or provider execution. Saving uses the existing
verified document totals worker and product-owned encrypted archive.
"""
import re
from datetime import date
from typing import Literal
from uuid import UUID, uuid4, uuid5

import httpx
from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from ithute_document_engine import archive, documents


class QuotedLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: documents.Label
    quantity: int = Field(strict=True, ge=1, le=99999)
    price: documents.Money


class NewQuotation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: UUID
    owner_id: UUID
    request_id: UUID
    company: documents.Label
    party: documents.Label
    issued: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    detail: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    currency: Literal["LSL", "ZAR", "USD", "EUR", "GBP"]
    tax: str = Field(pattern=r"^[0-9]{1,3}(\.[0-9]{1,2})?$")
    items: list[QuotedLine] = Field(min_length=1, max_length=50)

    def document(self):
        try:
            return documents.Document(kind="quotation", company=self.company,
                party=self.party, issued=date.fromisoformat(self.issued),
                detail=self.detail, currency=self.currency, tax=self.tax,
                items=[line.model_dump() for line in self.items])
        except ValueError:
            raise HTTPException(422, "Check quotation dates, tax and values") from None


def quotation_fields(document):
    return dict(company=document.company, party=document.party,
                issued=document.issued.isoformat(), detail=document.detail,
                currency=document.currency, tax=document.tax,
                items=[dict(description=line.description, quantity=line.quantity,
                            price=line.price) for line in document.items])


def validate_receipt(item, request_id, owner):
    doc = item["data"]
    if (doc.kind != "quotation" or item["tracked"] or item["revision"] != 1
            or not re.fullmatch(rf"QTN-{doc.issued.year}-[0-9]{{6,}}", doc.reference)
            or int(doc.reference.rsplit("-", 1)[-1]) < 1):
        raise HTTPException(409, "Review the current quotation")
    fields = quotation_fields(doc)
    expected = documents.Document(kind="quotation", reference=doc.reference, **fields)
    # A projected import or edited document must never be represented as
    # a verified exact creation receipt, even if visible fields match.
    if doc != expected:
        raise HTTPException(409, "Review the current quotation")
    return dict(tenant_id=owner.tenant_id, owner_id=owner.id, request_id=request_id,
                id=uuid5(owner.id, "quotation:" + request_id.hex), revision=1,
                reference=doc.reference, **fields,
                totals={k: f"{v:.2f}" for k, v in documents.calculate_totals(doc).items()})


def install_quotations(app, prefix, *, creator, read, get, store):
    @app.get(prefix + "/quotations")
    def prepare(scope=Depends(creator)):
        _, owner = scope
        return dict(tenant_id=owner.tenant_id, owner_id=owner.id, request_id=uuid4())

    @app.post(prefix + "/quotations")
    def create(request: NewQuotation, scope=Depends(creator)):
        db, owner = scope
        if (request.tenant_id, request.owner_id) != (owner.tenant_id, owner.id):
            raise HTTPException(403, "Document owner mismatch")
        if request.request_id.version != 4:
            raise HTTPException(422, "Invalid quotation request")
        document = request.document()
        key = uuid5(owner.id, "quotation:" + request.request_id.hex)
        # The creator dependency holds the existing exclusive owner lock.
        # Number assignment, encrypted archive and audit commit together.
        if db.scalar(select(store.archive.c.id).where(store.archive.c.id == key)):
            item = get(key, scope)
            receipt = validate_receipt(item, request.request_id, owner)
            document.reference = receipt["reference"]
            if item["data"] != document:
                raise HTTPException(409, "Quotation request has changed")
            return receipt
        try:
            document.reference = store.next_reference(db, owner.id, document)
            store.save(db, owner.id, archive.Save(data=document), create_id=key)
        except (httpx.HTTPError, RuntimeError, SQLAlchemyError):
            # An unavailable totals worker or failed commit cannot consume a
            # reference. A lost acknowledgement must use the same request ID.
            db.rollback()
            raise HTTPException(503, "Quotation save unconfirmed. Check the stored reference",
                                headers={"Cache-Control": "private, no-store"}) from None
        except ValueError:
            db.rollback()
            raise HTTPException(422, "Check quotation values") from None
        return validate_receipt(dict(data=document, revision=1, tracked=False),
                                request.request_id, owner)

    @app.get(prefix + "/quotations/receipt")
    def receipt(request_id: UUID, scope=read):
        _, owner = scope
        if request_id.version != 4:
            raise HTTPException(422, "Invalid quotation request")
        key = uuid5(owner.id, "quotation:" + request_id.hex)
        # Receipt recovery uses persisted exact data and local arithmetic,
        # never a second worker call, write, sequence reservation or dispatch.
        return validate_receipt(get(key, scope), request_id, owner)
