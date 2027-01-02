from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from ithute_shared import ProductAccess, ProductSession, Verifier

from .database import invoices, payments
from .catalog import LEGACY_PLAN_CODES
from .models import BillingPlan
from .pricing import _limits, calculate_overage
from .service import Billing
from .usage import Usage
from .trial_policy import TrialOffers


def create_app(*, verify: Verifier | None = None, sessions=None, meter=None, plan_drafts: bool = False, catalog_proposals: bool = False, trial_offers: TrialOffers | None = None, local_only: bool = False) -> FastAPI:
    app = FastAPI(title="Billing", openapi_url=None)
    access = ProductAccess("billing", verify)
    access.install(app)
    if type(plan_drafts) is not bool or (plan_drafts and sessions is None):
        raise ValueError("Plan drafts require explicit Billing storage")
    if type(catalog_proposals) is not bool or (catalog_proposals and sessions is None):
        raise ValueError("Catalog proposals require explicit Billing storage")
    if trial_offers is not None and (not isinstance(trial_offers, TrialOffers) or sessions is None):
        raise ValueError("Trial offers require explicit Billing storage and trusted policy")
    # The default assembly remains strict. A deliberately disconnected local
    # service still exposes licensed historical reads and cancellation, never
    # approximates usage or issues a new metered entitlement.
    if type(local_only) is not bool or (local_only and (sessions is None or meter is not None)):
        raise ValueError("Local-only Billing requires storage and no usage provider")
    if sessions is None and meter is None:
        return app
    if sessions is None or (meter is None and not local_only):
        raise ValueError("Both billing storage and usage provider are required")

    def usage(db, tenant):
        if meter is None:
            raise HTTPException(503, "Billing usage unavailable",
                                headers={"Cache-Control": "private, no-store"})
        try:
            reading = meter(tenant)
            if reading.tenant != tenant:
                raise ValueError("Usage scope changed")
            # Apply the same completeness and integer checks to custom providers.
            return Usage(tenant=tenant, **reading.metrics()).metrics()
        except (OSError, AttributeError, TypeError, ValueError, KeyError):
            raise HTTPException(
                503,
                "Billing usage unavailable",
                headers={"Cache-Control": "private, no-store"},
            ) from None

    service = Billing(usage)
    prefix = "/api/v1/billing/tenants/{tenant_id}"

    if plan_drafts:
        from .plan_drafts import install

        install(app, prefix, access, sessions, service, usage)

    if catalog_proposals:
        from .catalog_proposals import install
        install(app, prefix, access, sessions, service)

    if trial_offers is not None:
        from .trial_enrollment import install
        install(app, prefix, access, sessions, service, usage, trial_offers)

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

    @app.get(prefix + "/trial-review")
    def trial_review(tenant=Depends(authorize)):
        with sessions() as db:
            try:
                return service.trial_review(db, tenant)
            except (ValueError, LookupError, OverflowError):
                raise HTTPException(
                    409, "Trial history requires reconciliation",
                    headers={"Cache-Control": "private, no-store"},
                ) from None

    @app.get(prefix + "/plan-comparison")
    def compare(tenant=Depends(authorize)):
        """One tenant reading across the public catalog. Never issue an entitlement."""
        with sessions() as db:
            metrics = usage(db, tenant)
            plans = (
                service.public_plan_query()
                .where(BillingPlan.retired_at.is_(None))
                .order_by(BillingPlan.code)
            )
            items = []
            for plan in db.scalars(plans):
                code = plan.code.strip().casefold()
                if code.startswith("effective-") or code in LEGACY_PLAN_CODES:
                    continue
                overage = calculate_overage(plan, metrics)
                if (
                    not code
                    or not plan.name.strip()
                    or any(value < 0 for value in _limits(plan).values())
                    or any(value < 0 for value in overage["rates"].values())
                ):
                    raise HTTPException(
                        503,
                        "Plan comparison unavailable",
                        headers={"Cache-Control": "private, no-store"},
                    )
                exceeded = [item["metric"] for item in overage["items"]]
                coverage = "included"
                if exceeded:
                    coverage = "metered" if overage["fully_priced"] else "over_limit"
                items.append(
                    dict(
                        code=plan.code,
                        name=plan.name,
                        coverage=coverage,
                        exceeded=exceeded,
                    )
                )
            return {"tenant_id": str(tenant), "items": items}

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
