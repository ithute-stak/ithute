"""Deterministic identity for one exact applicant-reviewed request."""
import json
from uuid import uuid5


def creation_reference(tenant, applicant, company_name, plan_code):
    canonical = json.dumps(
        {"tenant": str(tenant), "applicant": str(applicant),
         "company_name": company_name, "plan_code": plan_code,
         "terms_accepted": True},
        sort_keys=True, separators=(",", ":"),
    )
    # Record identity only; not an authentication secret or a request credential.
    return uuid5(tenant, "customer_operations.application_request.v1:" + canonical)
