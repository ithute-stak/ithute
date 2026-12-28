import secrets
from datetime import datetime, timezone
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt.exceptions import InvalidTokenError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rbac import has_permission
from app.core.security import ALGORITHM, hash_password, hash_token
from app.db.session import get_db
from app.models import (
    ApiKey,
    FinanceRoleGrant,
    MembershipRole,
    MembershipStatus,
    ResellerAccount,
    ResellerCustomer,
    SubscriptionStatus,
    Tenant,
    TenantMembership,
    TenantStatus,
    TenantSubscription,
    User,
)
from app.services.ithute_auth import (
    IthuteAuthDisabled,
    IthuteAuthUnavailable,
    decode_ithute_access_token,
    ithute_auth_enabled,
)

bearer = HTTPBearer(auto_error=False)

# A reseller may operate customer service resources, but reseller delegation is
# deliberately narrower than becoming an actual member of the customer's
# organization. Identity administration, API keys, audit history and customer
# billing mutations remain customer/platform-owner responsibilities.
RESELLER_DELEGATED_PERMISSIONS = frozenset({
    "dns.read",
    "dns.manage",
    "mail.read",
    "mail.manage",
    "hosting.read",
    "hosting.manage",
    "billing.read",
})

# Commercial suspension is intentionally applied only to service-changing
# operations. Customers keep read access plus billing/payment access so they
# can inspect their account, export data where supported, and recover service
# without administrator intervention.
COMMERCIAL_SERVICE_MUTATIONS = frozenset({
    "dns.manage",
    "mail.manage",
    "hosting.manage",
    "api_keys.manage",
})


def _local_auth_allowed() -> bool:
    return settings.local_auth_enabled


def _decode_local_user(token: str, db: Session) -> User:
    if not _local_auth_allowed():
        raise HTTPException(status_code=401, detail="Local authentication is disabled")
    try:
        payload = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[ALGORITHM],
            options={"require": ["exp", "iat", "sub", "type"]},
        )
        if payload.get("type") != "access":
            raise HTTPException(status_code=401, detail="Invalid token type")
        user_id = UUID(str(payload.get("sub")))
        token_version = int(payload.get("sv", 0))
    except (InvalidTokenError, ValueError, TypeError) as exc:
        raise HTTPException(status_code=401, detail="Invalid token") from exc
    user = db.get(User, user_id)
    if not user or not user.is_active or token_version != user.session_version:
        raise HTTPException(status_code=401, detail="Inactive, expired, or unknown user")
    if user.central_auth_enforced:
        raise HTTPException(
            status_code=401,
            detail={
                "code": "CENTRAL_AUTH_REQUIRED",
                "message": "This account requires Ithute Central Authentication.",
            },
        )
    return user


def central_user_from_claims(claims: dict, db: Session) -> User:
    auth_user_id = UUID(str(claims["sub"]))
    user = db.scalar(select(User).where(User.auth_user_id == auth_user_id))

    if claims.get("is_platform_admin") is True:
        email = str(claims.get("email") or "").strip().lower()
        if not email:
            raise HTTPException(status_code=401, detail="Central platform owner token is missing an email claim")
        if user is None:
            user = db.scalar(select(User).where(User.email == email))
            if user is not None and user.auth_user_id not in (None, auth_user_id):
                raise HTTPException(status_code=409, detail="The system owner email is linked to another central identity")
        if user is None:
            user = User(
                email=email,
                auth_user_id=auth_user_id,
                password_hash=hash_password(secrets.token_urlsafe(48)),
                full_name="Ithute System Owner",
                is_platform_owner=True,
                is_active=True,
                email_verified_at=datetime.now(timezone.utc),
            )
            db.add(user)
        else:
            user.auth_user_id = auth_user_id
            user.is_platform_owner = True
            user.is_active = True
            user.email_verified_at = user.email_verified_at or datetime.now(timezone.utc)
            if not user.full_name.strip():
                user.full_name = "Ithute System Owner"
        db.commit()
        db.refresh(user)
        return user

    if not user or not user.is_active:
        raise HTTPException(
            status_code=401,
            detail={
                "code": "ITHUTE_ACCOUNT_NOT_LINKED",
                "message": "This !thute account is not linked to an Ithute platform user.",
            },
        )
    return user


def _decode_central_user(token: str, db: Session) -> User:
    try:
        claims = decode_ithute_access_token(token)
    except IthuteAuthDisabled as exc:
        raise HTTPException(status_code=401, detail="Invalid token") from exc
    except IthuteAuthUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="!thute Auth verification is temporarily unavailable",
        ) from exc
    except InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="Invalid token") from exc
    return central_user_from_claims(claims, db)


def _token_algorithm(token: str) -> str:
    try:
        header = jwt.get_unverified_header(token)
    except InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="Invalid token") from exc
    algorithm = str(header.get("alg") or "")
    if algorithm not in {ALGORITHM, "RS256"}:
        raise HTTPException(status_code=401, detail="Invalid token")
    return algorithm


def get_current_local_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    token = credentials.credentials if credentials else request.cookies.get(settings.access_cookie_name)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    if _token_algorithm(token) != ALGORITHM:
        raise HTTPException(status_code=401, detail="A current Ithute application session is required")
    return _decode_local_user(token, db)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    token = credentials.credentials if credentials else request.cookies.get(settings.access_cookie_name)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    algorithm = _token_algorithm(token)
    if algorithm == ALGORITHM:
        return _decode_local_user(token, db)
    if algorithm == "RS256" and ithute_auth_enabled():
        return _decode_central_user(token, db)
    raise HTTPException(status_code=401, detail="Invalid token")


def _finance_required_role(request: Request) -> str:
    method = request.method.upper()
    path = request.url.path.rstrip("/")

    if method in {"GET", "HEAD", "OPTIONS"}:
        return "viewer"
    if method == "DELETE":
        return "admin"

    admin_prefixes = (
        "/api/v1/finance/general-ledger",
        "/api/v1/finance/sender",
        "/api/v1/finance/control/tax-rates",
        "/api/v1/finance/governance/settings",
    )
    if path.startswith(admin_prefixes):
        return "admin"
    if "/finance/control/periods/" in path and (path.endswith("/lock") or path.endswith("/reopen")):
        return "admin"

    approver_paths = (
        "/api/v1/finance/control/refunds",
        "/api/v1/finance/completion/delivery-events",
    )
    if path.startswith(approver_paths):
        return "approver"
    if "/finance/governance/approvals/" in path and path.endswith("/decision"):
        return "approver"
    if "/finance/invoices/" in path and (path.endswith("/credit-notes") or path.endswith("/cancel")):
        return "approver"

    return "clerk"


def finance_role_for_user(db: Session, user_id: UUID) -> str | None:
    row = db.scalar(select(FinanceRoleGrant).where(FinanceRoleGrant.user_id == user_id, FinanceRoleGrant.active.is_(True)))
    return row.role if row else None


def require_platform_owner(
    request: Request,
    db: Session = Depends(get_db),
    current: User = Depends(get_current_user),
) -> User:
    if current.is_platform_owner:
        return current
    if request.url.path.startswith("/api/v1/finance"):
        role = finance_role_for_user(db, current.id)
        rank = {"viewer": 1, "clerk": 2, "approver": 3, "admin": 4}
        required = _finance_required_role(request)
        if role and rank.get(role, 0) >= rank[required]:
            return current
        raise HTTPException(status_code=403, detail=f"Finance role required: {required}")
    raise HTTPException(status_code=403, detail="Platform owner required")


def require_actual_platform_owner(current: User = Depends(get_current_user)) -> User:
    if not current.is_platform_owner:
        raise HTTPException(status_code=403, detail="Platform owner required")
    return current


def _require_tenant_service_ready(tenant: Tenant) -> None:
    if tenant.status != TenantStatus.active:
        raise HTTPException(status_code=403, detail="Tenant is suspended")
    if tenant.rejected_at is not None:
        raise HTTPException(status_code=403, detail="Customer application was not approved")
    if tenant.approved_at is None:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "CUSTOMER_APPROVAL_PENDING",
                "message": "This company application is awaiting Ithute administrator approval.",
            },
        )


def _require_commercial_mutation_ready(tenant: Tenant, permission: str, db: Session) -> None:
    if permission not in COMMERCIAL_SERVICE_MUTATIONS:
        return
    subscription = db.scalar(select(TenantSubscription).where(TenantSubscription.tenant_id == tenant.id))
    if subscription is None:
        # Existing pre-commercial tenants without a requested package remain
        # backward compatible. A customer originating from public onboarding
        # must have an approved subscription before changing service resources.
        if tenant.requested_plan_code:
            raise HTTPException(
                status_code=402,
                detail={
                    "code": "SUBSCRIPTION_REQUIRED",
                    "message": "An active Ithute subscription is required before changing service resources.",
                },
            )
        return
    if subscription.status in {SubscriptionStatus.active, SubscriptionStatus.trialing}:
        return
    if subscription.status == SubscriptionStatus.past_due:
        now = datetime.now(timezone.utc)
        if subscription.grace_ends_at is not None and subscription.grace_ends_at >= now:
            return
        raise HTTPException(
            status_code=402,
            detail={
                "code": "SUBSCRIPTION_GRACE_EXPIRED",
                "message": "The billing grace period has expired. Pay the outstanding invoice to change hosting, DNS or email services.",
            },
        )
    raise HTTPException(
        status_code=402,
        detail={
            "code": "SUBSCRIPTION_INACTIVE",
            "message": "The subscription is inactive. Reactivate it from Billing before changing service resources.",
        },
    )


def _require_api_subscription_ready(tenant: Tenant, db: Session) -> None:
    subscription = db.scalar(select(TenantSubscription).where(TenantSubscription.tenant_id == tenant.id))
    if subscription is None:
        if tenant.requested_plan_code:
            raise HTTPException(status_code=402, detail="Active subscription required")
        return
    if subscription.status in {SubscriptionStatus.active, SubscriptionStatus.trialing}:
        return
    if subscription.status == SubscriptionStatus.past_due:
        now = datetime.now(timezone.utc)
        if subscription.grace_ends_at is not None and subscription.grace_ends_at >= now:
            return
    raise HTTPException(status_code=402, detail="Subscription is not active for API access")


def require_tenant_membership(tenant_id: UUID, db: Session, current: User) -> TenantMembership:
    tenant = db.get(Tenant, tenant_id)
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")
    if not current.is_platform_owner:
        _require_tenant_service_ready(tenant)
    membership = db.scalar(
        select(TenantMembership).where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.user_id == current.id,
        )
    )
    if not membership or membership.status != MembershipStatus.active:
        raise HTTPException(status_code=403, detail="Active tenant membership required")
    return membership


def _has_reseller_customer_delegation(tenant_id: UUID, permission: str, db: Session, current: User) -> bool:
    if permission not in RESELLER_DELEGATED_PERMISSIONS:
        return False
    rows = db.execute(
        select(ResellerAccount, TenantMembership)
        .join(ResellerCustomer, ResellerCustomer.reseller_id == ResellerAccount.id)
        .join(
            TenantMembership,
            (TenantMembership.tenant_id == ResellerAccount.tenant_id)
            & (TenantMembership.user_id == current.id),
        )
        .where(
            ResellerCustomer.customer_tenant_id == tenant_id,
            ResellerAccount.status == "active",
            TenantMembership.status == MembershipStatus.active,
            TenantMembership.role == MembershipRole.tenant_admin,
        )
    ).first()
    return rows is not None


def require_tenant_permission(tenant_id: UUID, permission: str, db: Session, current: User) -> TenantMembership | None:
    tenant = db.get(Tenant, tenant_id)
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")
    if current.is_platform_owner:
        return None
    _require_tenant_service_ready(tenant)
    membership = db.scalar(
        select(TenantMembership).where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.user_id == current.id,
        )
    )
    if membership is not None and membership.status == MembershipStatus.active:
        if not has_permission(membership.role, permission):
            raise HTTPException(status_code=403, detail=f"Permission required: {permission}")
        _require_commercial_mutation_ready(tenant, permission, db)
        return membership
    if _has_reseller_customer_delegation(tenant_id, permission, db, current):
        _require_commercial_mutation_ready(tenant, permission, db)
        return None
    raise HTTPException(status_code=403, detail="Active tenant membership or authorized reseller delegation required")


def authenticate_api_key(raw_key: str, db: Session) -> ApiKey:
    key = db.scalar(select(ApiKey).where(ApiKey.key_hash == hash_token(raw_key)))
    now = datetime.now(timezone.utc)
    if not key or key.revoked_at is not None or (key.expires_at is not None and key.expires_at <= now):
        raise HTTPException(status_code=401, detail="Invalid or expired API key")
    if key.tenant_id is not None:
        tenant = db.get(Tenant, key.tenant_id)
        if tenant is None:
            raise HTTPException(status_code=401, detail="Invalid API key tenant")
        _require_tenant_service_ready(tenant)
        _require_api_subscription_ready(tenant, db)
    return key
