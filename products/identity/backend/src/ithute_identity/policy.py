"""Legacy tenant policy. Product-specific grants never inherit these roles."""

from fastapi import HTTPException

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "tenant_admin": frozenset({
        "identity.manage",
        "dns.read", "dns.manage",
        "mail.read", "mail.manage",
        "hosting.read", "hosting.manage",
        "audit.read",
        "api_keys.manage",
        "billing.read", "billing.manage",
    }),
    "dns_admin": frozenset({"dns.read", "dns.manage", "audit.read"}),
    "mail_admin": frozenset({"mail.read", "mail.manage", "audit.read"}),
    "auditor": frozenset({"dns.read", "mail.read", "hosting.read", "audit.read", "billing.read"}),
    "member": frozenset({"profile.read"}),
}


def has_permission(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, frozenset())


def select_provider(algorithm: str, *, local_algorithm: str, local_only: bool, central_enabled) -> str:
    """Dispatch only. The selected provider still verifies the complete credential."""
    if algorithm == local_algorithm:
        return "local"
    if local_only:
        raise HTTPException(401, "A current Ithute application session is required")
    if algorithm == "RS256" and central_enabled():
        return "central"
    raise HTTPException(401, "Invalid token")


def validate_local_session(user, token_version: int):
    if not user or not user.is_active or token_version != user.session_version:
        raise HTTPException(401, "Inactive, expired, or unknown user")
    if user.central_auth_enforced:
        raise HTTPException(401, {
            "code": "CENTRAL_AUTH_REQUIRED",
            "message": "This account requires Ithute Central Authentication.",
        })
    return user
