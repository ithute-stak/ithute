"""Explicit, trusted policy for non-renewing standalone evaluation trials."""
from datetime import datetime, timedelta
from hashlib import sha256
import json
import re
from types import MappingProxyType
from uuid import UUID, uuid5, NAMESPACE_URL


PROVIDER = "standalone-trial"
LIMIT_KEYS = {
    "mailboxes", "domains", "storage_bytes", "api_keys", "hosted_projects",
    "hosting_storage_bytes", "hosting_memory_mb_per_project",
    "hosting_cpu_millicores_per_project", "hosting_pids_per_project",
    "hosting_database_count", "hosting_database_storage_bytes", "hosting_source_storage_bytes",
}
USAGE_KEYS = {
    "mailboxes", "domains", "allocated_storage_bytes", "api_keys", "hosted_projects",
    "hosting_storage_bytes", "hosting_database_count",
    "hosting_database_storage_bytes", "hosting_source_storage_bytes",
}


class TrialOffers:
    """Tenant and existing free plan IDs, with approved duration in whole days.

    No defaults, implicit tenant enrollment, provider calls, or public policy
    mutation. Configuration is copied so caller mutation cannot change a review.
    An empty policy can retain access to previously issued local receipts.
    """
    def __init__(self, offers):
        result = {}
        for tenant, items in offers.items():
            if not isinstance(tenant, UUID) or not items:
                raise ValueError("Explicit tenant and plan IDs required")
            plans = {}
            for plan, days in items.items():
                if not isinstance(plan, UUID) or type(days) is not int or not 1 <= days <= 90:
                    raise ValueError("Invalid approved trial duration")
                plans[plan] = days
            result[tenant] = MappingProxyType(plans)
        self._offers = MappingProxyType(result)

    def for_tenant(self, tenant):
        return self._offers.get(tenant, MappingProxyType({}))


def _sha(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             allow_nan=False).encode("utf-8")).hexdigest()


def review(tenant, actor, operation, plan_id, name, code, days, terms, usage, limits,
           prior=None):
    material = dict(version=1, tenant_id=str(tenant), actor=actor,
                    operation=operation, plan_id=str(plan_id), name=name, code=code,
                    days=days, terms=terms, usage=usage, limits=limits, prior=prior)
    return dict(material, review=digest(material))


def subscription_id(checked):
    return uuid5(NAMESPACE_URL, "ithute.billing.local-trial.v1:" + checked["review"])


def receipt(checked, ident, start, end, recorded):
    result = dict(checked, subscription_id=str(ident),
                  start=start.isoformat(timespec="microseconds"),
                  end=end.isoformat(timespec="microseconds"),
                  recorded=recorded.isoformat(timespec="microseconds"))
    result["receipt_digest"] = digest(result)
    verify_receipt(result)
    return result


def verify_receipt(value):
    fields = {"version", "tenant_id", "actor", "operation", "plan_id", "name",
              "code", "days", "terms", "usage", "limits", "prior"}
    extras = {"review", "subscription_id", "start", "end", "recorded", "receipt_digest"}
    if set(value) != fields | extras or type(value["version"]) is not int or value["version"] != 1:
        raise ValueError("Invalid trial record")
    if digest({k:v for k,v in value.items() if k != "receipt_digest"}) != value["receipt_digest"]:
        raise ValueError("Trial receipt changed")
    checked = {key: value[key] for key in fields}
    if digest(checked) != value["review"]:
        raise ValueError("Trial review changed")
    for key in ("tenant_id", "plan_id", "subscription_id"):
        if str(UUID(value[key])) != value[key]:
            raise ValueError("Invalid trial identifier")
    if (not isinstance(value["actor"], str) or not value["actor"] or
            not isinstance(value["name"], str) or not value["name"] or
            not isinstance(value["code"], str) or not value["code"] or
            type(value["days"]) is not int or not 1 <= value["days"] <= 90 or
            not _sha(value["terms"]) or
            not isinstance(value["limits"], dict) or set(value["limits"]) != LIMIT_KEYS or
            not all(type(v) is int and v >= 0 for v in value["limits"].values())):
        raise ValueError("Invalid reviewed values")
    times = [datetime.fromisoformat(value[k]) for k in ("start", "end", "recorded")]
    start, end, recorded = times
    if (any(t.utcoffset() != timedelta(0) or t.isoformat(timespec="microseconds") != value[k]
            for t, k in zip(times, ("start", "end", "recorded"))) or
            end - start != timedelta(days=value["days"])):
        raise ValueError("Invalid reviewed trial period")
    if value["operation"] == "start":
        if (value["prior"] is not None or not isinstance(value["usage"], dict) or
                not all(type(v) is int and v >= 0 for v in value["usage"].values()) or
                set(value["usage"]) != USAGE_KEYS or str(subscription_id(value)) != value["subscription_id"] or
                recorded != start):
            raise ValueError("Invalid trial start")
    elif value["operation"] == "cancel":
        if (not _sha(value["prior"]) or
                value["usage"] is not None or recorded < start):
            raise ValueError("Invalid trial cancellation")
    else:
        raise ValueError("Unknown trial action")
    return dict(value)
