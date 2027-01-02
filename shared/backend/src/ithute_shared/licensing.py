"""Product-local projections from trusted billing records. No checkout or network I/O."""

from dataclasses import dataclass
import re
from time import time
from types import MappingProxyType

from fastapi import Depends, HTTPException
from fastapi.responses import JSONResponse


def _key(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[a-z][a-z0-9_.-]{0,127}", value
    ):
        raise ValueError("Invalid entitlement key")
    return value


@dataclass(frozen=True, slots=True)
class Subscription:
    tenant: str
    plan: str
    status: str
    starts: int
    ends: int
    grace_ends: int | None = None

    def __post_init__(self):
        _key(self.plan)
        if (
            not isinstance(self.tenant, str)
            or not self.tenant
            or self.tenant.strip() != self.tenant
            or not self.tenant.isprintable()
        ):
            raise ValueError("Invalid tenant")
        if self.status not in {"active", "trialing", "past_due", "canceled"}:
            raise ValueError("Unknown subscription state")
        if (
            type(self.starts) is not int
            or type(self.ends) is not int
            or not 0 <= self.starts < self.ends
        ):
            raise ValueError("Invalid subscription period")
        if self.grace_ends is not None and (
            type(self.grace_ends) is not int
            or self.grace_ends < self.starts
            or self.status != "past_due"
        ):
            raise ValueError("Invalid grace period")

    def valid(self, now):
        if now < self.starts or self.status == "canceled":
            return False
        if self.status == "past_due":
            return self.grace_ends is not None and now < self.grace_ends
        return now < self.ends


class ProductLicenses:
    """An explicitly installed snapshot. A licence can restrict but never grant a role."""

    def __init__(self, product, plans, subscriptions, *, required=None):
        self.product = _key(product)
        local = {}
        for code, bundle in plans.items():
            _key(code)
            if not isinstance(bundle, dict):
                raise ValueError("Expected a product to feature mapping")
            features = bundle.get(product, ())
            if not isinstance(features, (list, tuple, set, frozenset)):
                raise ValueError("Expected a feature collection")
            local[code] = frozenset(_key(key) for key in features)
        grants = {}
        for sub in subscriptions:
            if not isinstance(sub, Subscription) or sub.plan not in local:
                raise ValueError("Unknown subscription or plan")
            if local[sub.plan]:
                grants.setdefault(sub.tenant, []).append((sub, local[sub.plan]))
        self._grants = MappingProxyType({t: tuple(rows) for t, rows in grants.items()})
        self.required = MappingProxyType(
            {_key(k): _key(v) for k, v in (required or {}).items()}
        )

    def features(self, tenant):
        now = int(time())
        return frozenset(
            feature
            for sub, features in self._grants.get(tenant, ())
            if sub.valid(now)
            for feature in features
        )

    def permits(self, tenant, permission):
        feature = self.required.get(permission)
        return feature is None or feature in self.features(tenant)

    def install(self, app):
        access = getattr(app.state, "access", None)
        if (
            access is None
            or access.product != self.product
            or access.licenses is not None
        ):
            raise ValueError("Expected an unbound matching product")
        access.licenses = self
        path = f"/api/v1/{self.product}/tenants/{{tenant_id}}/license"

        @app.get(path)
        def current_license(tenant_id: str, grant=Depends(access.authenticate)):
            headers = {"Cache-Control": "private, no-store"}
            if grant.tenant != tenant_id:
                raise HTTPException(403, "Access denied", headers=headers)
            return JSONResponse(
                {
                    "product": self.product,
                    "tenant": grant.tenant,
                    "features": sorted(self.features(grant.tenant)),
                },
                headers=headers,
            )
