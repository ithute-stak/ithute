"""Optional product-local, read/prepare-only surface for the standalone editor.

Reuse the existing version engine and trusted owner binding. The client never
supplies an address or a new owner; scope is the opaque receipt from its own
library. Legacy host routes and their methods remain unchanged.
"""
from typing import Any
from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response
from pydantic import ValidationError
from .models import Document, Library, Revision, Snapshot


def standalone_endpoints(resolve, *, get_db, store):
    router = APIRouter(prefix="/api/v1/office/tenants/{tenant_id}/documents")
    reads = {"list": (Library, store.listing), "history": (Document, store.history),
             "open": (Revision, store.read)}

    def checked(schema, data, account):
        if "address" in data:
            raise HTTPException(422, "Unexpected document identity")
        try:
            return schema.model_validate({**data, "address": account[0]})
        except ValidationError:
            # Do not attach potentially private document fields to errors.
            raise HTTPException(422, "Invalid document request") from None

    def result(payload, account, value, response, tenant_id):
        response.headers["Cache-Control"] = "private, no-store"
        return {**payload, "scope": account[1], "kind": value.kind,
                "tenant": tenant_id, "product": "office"}

    @router.get("")
    def read(tenant_id: str, request: Request, response: Response, account=Depends(resolve), db=Depends(get_db)):
        pairs = request.query_params.multi_items()
        data = dict(pairs)
        if len(data) != len(pairs):
            raise HTTPException(422, "Repeated document field")
        action = data.pop("action", None)
        if action not in reads:
            raise HTTPException(422, "Unknown document lookup")
        if "revision" in data:
            raw = data["revision"]
            if not (raw.isascii() and raw.isdecimal() and len(raw) <= 10 and raw[0] != "0"):
                raise HTTPException(422, "Invalid revision")
            data["revision"] = int(raw)
        schema, operation = reads[action]
        value = checked(schema, data, account)
        return result(operation(db, account[1], value), account, value, response, tenant_id)

    @router.post("")
    def save(tenant_id: str, response: Response, body: Any = Body(...), account=Depends(resolve), db=Depends(get_db)):
        # The new opt-in surface supports only a reviewed version save;
        # permanent whole-document deletion is not exposed here.
        if not isinstance(body, dict):
            raise HTTPException(422, "Invalid document request")
        value = checked(Snapshot, body, account)
        return result(store.write(db, account[1], value), account, value, response, tenant_id)

    return router
