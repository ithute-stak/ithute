from fastapi import Depends, FastAPI, HTTPException


def create_app(*, login=None, cloud=None, owner=None) -> FastAPI:
    app = FastAPI(title="Office", openapi_url=None)
    if login is not None:
        access = login.install(app, "office")
    if cloud is not None or owner is not None:
        if login is None or owner is None or cloud is None:
            raise ValueError("Login, owner directory and cloud storage required")

        def resolve(grant=Depends(access.authenticate)):
            if "office.documents" not in grant.permissions:
                raise HTTPException(403, "Document access required")
            # Office uses an authenticated owner binding rather than a tenant
            # path. Honour an explicitly installed product licence at this
            # same boundary; a licence never grants the document permission.
            # A standalone deployment that has not configured a licensing
            # adapter retains its existing local access contract.
            licenses = getattr(access, "licenses", None)
            if licenses is not None and not licenses.permits(grant.tenant, "office.documents"):
                raise HTTPException(403, "Feature unavailable",
                                    headers={"Cache-Control": "no-store"})
            binding = owner(grant.tenant, grant.subject)
            if not binding or not all(binding):
                raise HTTPException(403, "Document owner unavailable")
            return binding

        app.include_router(cloud.routes("/api/v1/office/documents", resolve))
    return app
