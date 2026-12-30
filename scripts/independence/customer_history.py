"""Offline Customer Operations evidence checks. No audit writes or repairs."""

from sqlalchemy import select
from ithute_customer_operations.storage import AuditLog
from ithute_shared.login.storage import accounts


def require_events(
    read, action, resource_type, scope, present, *, participants=(), operator=None
):
    """Match each tenant's existing destination to exactly one v1 import record."""
    keys = [str(resource) for resource in scope.values()]
    query = (
        select(
            AuditLog.tenant_id,
            AuditLog.resource_type,
            AuditLog.resource_id,
            AuditLog.actor_user_id,
        )
        .where(AuditLog.action == action, AuditLog.resource_id.in_(keys))
        .order_by(AuditLog.id)
        .limit(len(keys) + 1)
    )
    seen = set()
    for tenant, kind, resource, actor in read(query):
        if (
            tenant not in present
            or tenant in seen
            or kind != resource_type
            or resource != str(scope[tenant])
            or not actor.int
            or actor in participants
            or (operator is not None and actor != operator)
        ):
            raise ValueError("Conflicting customer import evidence")
        seen.add(tenant)
    if seen != present:
        raise ValueError("Missing customer import evidence")


def require_inactive(read, tenant, participants):
    """Only an existing inactive subject without grants may own staged data."""
    expected = {str(actor) for actor in participants}
    found = read(
        select(accounts.c.subject, accounts.c.active, accounts.c.permissions)
        .where(accounts.c.tenant == str(tenant), accounts.c.subject.in_(expected))
        .order_by(accounts.c.subject)
    ).all()
    if found != [(subject, False, []) for subject in sorted(expected)]:
        raise ValueError("Inactive customer subjects without permissions required")
