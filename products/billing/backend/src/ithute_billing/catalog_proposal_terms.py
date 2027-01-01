"""Pure, versioned validation and identity for internal catalog proposals."""
import hashlib
import json
import re
from uuid import NAMESPACE_URL, UUID, uuid5

TERM_KEYS = {"source_plan_id", "name", "monthly_minor", "mailboxes", "domains", "minimum_months"}


def uuid_text(value):
    if type(value) is not str or str(UUID(value)) != value:
        raise ValueError("Invalid identifier")
    return value


def digest(value):
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("ascii")).hexdigest()


def validate_terms(value):
    if type(value) is not dict or set(value) != TERM_KEYS:
        raise ValueError("Invalid proposal terms")
    uuid_text(value["source_plan_id"])
    name = value["name"]
    if (type(name) is not str or not 2 <= len(name) <= 120 or
            name != name.strip() or not name.isprintable()):
        raise ValueError("Invalid proposal name")
    limits = {"monthly_minor": 2147483647, "mailboxes": 100000,
              "domains": 100000, "minimum_months": 120}
    for field, limit in limits.items():
        val = value[field]
        if type(val) is not int or not 0 <= val <= limit:
            raise ValueError("Invalid proposal term")
    return dict(value)


def review(tenant, actor, source, terms):
    terms = validate_terms(terms)
    uuid_text(tenant)
    if (type(actor) is not str or not actor or
            set(source) != {"code", "name", "currency", "terms_digest"} or
            not all(type(x) is str and x and x.isprintable() for x in source.values()) or
            not re.fullmatch(r"[A-Z]{3}", source["currency"]) or
            not re.fullmatch(r"[0-9a-f]{64}", source["terms_digest"])):
        raise ValueError("Invalid proposal context")
    body = {"tenant_id": tenant, "requester": actor, "source": dict(source), **terms}
    token = digest({"version": "billing.catalog-proposal.v1", **body})
    return {**body, "proposal_id": str(uuid5(NAMESPACE_URL, "billing.catalog-proposal.v1:" + token)),
            "review": token, "commercial_effect": False}


def verify_review(value):
    if type(value) is not dict:
        raise ValueError("Invalid review")
    expected = review(value["tenant_id"], value["requester"], value["source"],
                      {key: value[key] for key in TERM_KEYS})
    if value != expected or value.get("commercial_effect") is not False:
        raise ValueError("Review requires reconciliation")
    return expected
