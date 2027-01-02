"""Bind a document repository to authenticated host dependencies."""

from fastapi import APIRouter, Depends, HTTPException, Response

from .models import Document, Library, Revision, Snapshot
from .store import VersionStore


def endpoints(prefix, resolve, *, get_db, store: VersionStore):
    routes = APIRouter(prefix=prefix, tags=["imail-office"])

    def register(path, schema, operation):
        def handle(
            body: schema,
            response: Response,
            account=Depends(resolve),
            db=Depends(get_db),
        ):
            response.headers["Cache-Control"] = "private, no-store"
            address, owner = account
            if body.address.lower() != address.lower():
                raise HTTPException(403, "Mailbox changed")
            result = operation(db, owner, body)
            # Bind the receipt to the resolved owner even for overlapping IDs.
            return {**result, "scope": owner, "kind": body.kind}

        routes.add_api_route(
            "/" + path,
            handle,
            methods=["POST"],
            name="office_" + resolve.__name__ + "_" + path,
        )

    register("list", Library, store.listing)
    register("history", Document, store.history)
    register("open", Revision, store.read)
    register("save", Snapshot, store.write)
    register("remove", Revision, store.remove)
    return routes
