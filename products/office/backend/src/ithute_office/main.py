from fastapi import Depends, FastAPI, HTTPException


def create_app(*, login=None, cloud=None, owner=None, standalone_documents=False) -> FastAPI:
    if type(standalone_documents) is not bool:
        raise ValueError("Explicit standalone document configuration required")
    if standalone_documents and (login is None or cloud is None or owner is None):
        raise ValueError("Standalone documents require login, owner and cloud storage")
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
            from .cloud.ownership import OwnerDirectoryUnavailable

            try:
                binding = owner(grant.tenant, grant.subject)
            except OwnerDirectoryUnavailable:
                raise HTTPException(503, "Office owner directory unavailable",
                                    headers={"Cache-Control": "no-store"}) from None
            if not binding or not all(binding):
                raise HTTPException(403, "Document owner unavailable")
            return binding

        app.include_router(cloud.routes("/api/v1/office/documents", resolve))

        if standalone_documents:
            import re
            from .cloud.standalone import standalone_endpoints

            def tenant_resolve(tenant_id: str, grant=Depends(access.authenticate)):
                if grant.tenant != tenant_id:
                    raise HTTPException(403, "Document tenant unavailable")
                binding = resolve(grant)
                if (not isinstance(binding, (tuple, list)) or len(binding) != 2
                        or not isinstance(binding[0], str) or not 1 <= len(binding[0]) <= 320
                        or not isinstance(binding[1], str)
                        or not re.fullmatch(r"[0-9a-f]{64}", binding[1])):
                    raise HTTPException(403, "Document owner unavailable")
                return binding

            app.include_router(standalone_endpoints(
                tenant_resolve, get_db=cloud.get_db, store=cloud.store,
            ))
    return app
