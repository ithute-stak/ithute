"""Offline Customer Operations evidence checks. No audit writes or repairs."""

from sqlalchemy import (
    inspect,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    Table,
    Text,
    Uuid,
    func,
    or_,
    select,
    text,
)
from ithute_customer_operations.storage import Account, AuditLog
from ithute_shared.login.storage import accounts, sessions
from ithute_shared.login.lifecycle import tickets
from ithute_shared.security.storage import devices, factors, members, requests

from .target_contract import require_product_store, require_history_store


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
        apply=apply,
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


# Independent metadata: a normal application startup must never create this
# historical store. The only parent is the existing local customer account.
APPROVAL_IMPORT = "seed.application.approved.v1"
archived_approvals = Table(
    "approved_trials_v1",
    MetaData(schema="customer_operations"),
    Column(
        "tenant_id", Uuid, ForeignKey(Account.__table__.c.tenant_id), primary_key=True
    ),
    *(
        Column(name, Uuid, nullable=False, unique=True)
        for name in ("profile", "membership", "submission", "decision", "subscription")
    ),
    *(
        Column(name, Uuid, nullable=False)
        for name in ("applicant", "reviewer", "plan_id")
    ),
    *(
        Column(name, Text, nullable=False)
        for name in ("company_name", "plan_code", "terms")
    ),
    Column("period_days", Integer, nullable=False),
    *(
        Column(name, DateTime(timezone=True), nullable=False)
        for name in (
            "created_at",
            "approved_at",
            "event_at",
            "subscription_created",
            "period_start",
            "period_end",
            "cutoff",
        )
    ),
)


def require_archive_shape(db):
    """Reject changes to the explicit v1 layout before any archive write."""
    table = archived_approvals
    columns = inspect(db).get_columns(table.name, schema=table.schema)
    if len(columns) != len(table.columns):
        raise ValueError("Unexpected approval archive layout")
    for item in columns:
        column = table.c.get(item["name"])
        if (
            column is None
            or item["nullable"]
            or item.get("default") is not None
            or item.get("identity")
            or item.get("computed")
            or item["type"].compile(dialect=db.dialect)
            != column.type.compile(dialect=db.dialect)
        ):
            raise ValueError("Unexpected approval archive field")


def require_no_approval(db, tenant, *, apply):
    """A staged approval can never be reintroduced as pending or rejected."""
    table = archived_approvals
    if db.scalar(
        text("SELECT to_regclass('customer_operations.approved_trials_v1') IS NOT NULL")
    ):
        require_history_store(db, table, apply=apply)
        require_archive_shape(db)
        if db.scalar(select(select(table).where(table.c.tenant_id == tenant).exists())):
            raise ValueError("Prior approved trial requires review")
    audit = AuditLog.__table__
    if db.scalar(
        select(
            select(audit)
            .where(
                audit.c.action.in_((APPROVAL_IMPORT, "customer.application.approve")),
                or_(
                    audit.c.tenant_id == tenant,
                    func.lower(audit.c.resource_id) == str(tenant),
                ),
            )
            .exists()
        )
    ):
        raise ValueError("Prior approval event requires review")


def check_decision_events(
    read, tenant, participants, history, exists, action, operator
):
    """Require the original event pair and a single separate import record."""
    audit = AuditLog.__table__
    expected = dict(history) if exists else {}
    imported = False
    related = or_(
        audit.c.tenant_id == tenant, func.lower(audit.c.resource_id) == str(tenant)
    )
    actions = or_(
        audit.c.action.startswith("customer.application."),
        audit.c.action.startswith("seed.application."),
    )
    for event in read(
        select(audit)
        .where(or_(audit.c.id.in_(history), related & actions))
        .order_by(audit.c.id)
        .limit(4)
    ).mappings():
        if event.action == action:
            if (
                imported
                or not exists
                or event.id in history
                or event.tenant_id != tenant
                or event.resource_type != "application"
                or event.resource_id != str(tenant)
                or event.actor_user_id in participants
                or not event.actor_user_id.int
                or (operator is not None and event.actor_user_id != operator)
            ):
                raise ValueError("Invalid decision import record")
            imported = True
        elif dict(event) != expected.pop(event.id, None):
            raise ValueError("Unexpected decision history")
    if expected or imported != exists:
        raise ValueError("Partial application history")
    return imported
