from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from ithute_shared import ProductAccess, ProductSession, Verifier

from .database import invoices, payments
from .service import Billing
from .usage import Usage


def create_app(*, verify: Verifier | None = None, sessions=None, meter=None) -> FastAPI:
    app = FastAPI(title="Billing", openapi_url=None)
    access = ProductAccess("billing", verify)
    access.install(app)
    if sessions is None and meter is None:
        return app
    if sessions is None or meter is None:
        raise ValueError("Both billing storage and usage provider are required")

    def usage(db, tenant):
        try:
            reading = meter(tenant)
            if reading.tenant != tenant:
                raise ValueError("Usage scope changed")
            # Apply the same completeness and integer checks to custom providers.
            return Usage(tenant=tenant, **reading.metrics()).metrics()
        except (OSError, AttributeError, TypeError, ValueError, KeyError):
            raise HTTPException(
                503, "Billing usage unavailable", headers={"Cache-Control": "private, no-store"}
            ) from None

    service = Billing(usage)
    prefix = "/api/v1/billing/tenants/{tenant_id}"

    def authorize(
        response: Response,
        grant: ProductSession = Depends(access.require("billing.read")),
    ):
        response.headers["Cache-Control"] = "private, no-store"
        try:
            return UUID(grant.tenant)
        except ValueError:
            raise HTTPException(403, "Invalid tenant") from None

    @app.get(prefix + "/summary")
    def summary(tenant=Depends(authorize)):
        with sessions() as db:
            return service.billing_summary(db, tenant)

    @app.get(prefix + "/entitlements/{resource}")
    def entitlement(
        resource: str,
        requested_storage_bytes: int = Query(default=0, ge=0),
        tenant=Depends(authorize),
    ):
        with sessions() as db:
            try:
                return service.entitlement_decision(
                    db, tenant, resource, requested_storage_bytes
                )
            except ValueError:
                raise HTTPException(422, "Invalid entitlement request") from None

    @app.get(prefix + "/invoices")
    def history(tenant=Depends(authorize)):
        with sessions() as db:
            return {"items": invoices(db, tenant)}

    @app.get(prefix + "/payments")
    def events(tenant=Depends(authorize)):
        with sessions() as db:
            return {"items": payments(db, tenant)}

    return app
