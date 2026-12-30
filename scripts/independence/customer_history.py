"""Offline Customer Operations evidence checks. No audit writes or repairs."""

from sqlalchemy import or_, select, text
from ithute_customer_operations.storage import AuditLog
from ithute_shared.login.storage import accounts, sessions
from ithute_shared.login.lifecycle import tickets
from ithute_shared.security.storage import devices, factors, members, requests

from .target_contract import require_product_store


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


def require_inactive(db, tenant, participants, *, apply):
    """Only an existing inactive subject without grants may own staged data."""
    expected = {str(actor) for actor in participants}
    query = (
        select(accounts.c.subject, accounts.c.active, accounts.c.permissions)
        .where(accounts.c.tenant == str(tenant), accounts.c.subject.in_(expected))
        .order_by(accounts.c.subject)
    )
    found = db.execute(query.with_for_update() if apply else query).all()
    if found != [(subject, False, []) for subject in sorted(expected)]:
        raise ValueError("Inactive customer subjects without permissions required")
    # A disabled account can still own a role or an unresolved request.
    security = (devices, factors, members, requests)
    present = db.scalar(text("""
        SELECT count(*) FROM pg_catalog.pg_class
        WHERE relnamespace='product_login'::regnamespace
          AND relname IN ('security_devices','security_factors','security_members','security_requests','security_events')
    """))
    if present not in (0, 5):
        raise ValueError("Incomplete security schema")
    has_tickets = db.scalar(
        text(
            "SELECT pg_catalog.to_regclass('product_login.account_tickets') IS NOT NULL"
        )
    )
    require_product_store(
        db,
        "customer_operations",
        sessions,
        *(security if present else ()),
        *((tickets,) if has_tickets else ()),
        apply=apply
    )
    subjects = sorted(expected)
    scope = (accounts.c.tenant == str(tenant)) & accounts.c.subject.in_(subjects)
    keys = select(accounts.c.id).where(scope)
    if db.scalar(
        select(
            keys.where(
                or_(
                    accounts.c.issuer.is_not(None),
                    accounts.c.external_id.is_not(None),
                    accounts.c.salt.is_not(None),
                    accounts.c.digest.is_not(None),
                )
            ).exists()
        )
    ):
        raise ValueError("Unlinked local placeholders required")
    # A recovery can still name a renamed account by id. An invitation
    # without an account id can reserve its username within this tenant.
    if has_tickets and db.scalar(
        select(
            select(tickets.c.digest)
            .where(
                or_(
                    tickets.c.account.in_(keys),
                    (tickets.c.tenant == str(tenant))
                    & or_(
                        tickets.c.subject.in_(subjects),
                        tickets.c.name.in_(select(accounts.c.username).where(scope)),
                    ),
                )
            )
            .exists()
        )
    ):
        raise ValueError("Existing registration or recovery history requires review")
    for table in ((sessions, devices, factors, members) if present else (sessions,)):
        if db.scalar(
            select(select(table.c.account).where(table.c.account.in_(keys)).exists())
        ):
            raise ValueError("Existing session, device, factor or role requires review")
    if present and db.scalar(
        select(
            select(requests.c.id)
            .where(
                requests.c.tenant == str(tenant),
                or_(
                    requests.c.target.in_(subjects), requests.c.requester.in_(subjects)
                ),
            )
            .exists()
        )
    ):
        raise ValueError("Historical role request requires review")
