from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from fastapi import Request

from .errors import AccessError


@dataclass(frozen=True, slots=True)
class Principal:
    subject: str
    tenant: str

    def __post_init__(self):
        if not self.subject.strip() or not self.tenant.strip():
            raise ValueError("Subject and tenant are required")


# The host verifies credentials, membership and tenant status for this request.
Authenticator = Callable[[Request], Awaitable[Principal | None]]


def require_tenant(authenticate: Authenticator):
    async def dependency(request: Request, tenant_id: str) -> Principal:
        principal = await authenticate(request)
        if principal is None:
            raise AccessError.UNAUTHENTICATED.exception()
        if principal.tenant != tenant_id:
            raise AccessError.FORBIDDEN.exception()
        return principal

    return dependency
