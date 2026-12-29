"""Only explicitly registered, tenant-scoped aggregate reports cross products."""

from time import time
from fastapi import Depends, HTTPException, Response


def install(app, access, sources):
    sources = dict(sources)

    @app.get("/api/v1/security/tenants/{tenant_id}/oversight/{product}")
    def overview(
        product: str,
        response: Response,
        grant=Depends(access.require("security.oversight")),
    ):
        response.headers["Cache-Control"] = "private, no-store"
        source = sources.get((grant.tenant, product))
        if source is None:
            raise HTTPException(404, "No oversight binding")
        try:
            report = source(grant.tenant)
            keys = {"at", "failed", "blocked", "pending", "revocations"}
            if (
                type(report) is not dict
                or set(report) != keys | {"tenant", "product"}
                or report["tenant"] != grant.tenant
                or report["product"] != product
                or any(type(report[k]) is not int or report[k] < 0 for k in keys)
                or not 0 <= int(time()) - report["at"] <= 300
                or report["blocked"] > report["failed"]
            ):
                raise ValueError()
            return report
        except Exception:
            raise HTTPException(
                503, "Oversight unavailable", headers={"Cache-Control": "no-store"}
            ) from None
