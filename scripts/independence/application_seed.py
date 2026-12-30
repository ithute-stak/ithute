"""Pending applications v1, for an explicitly approved offline snapshot only."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, text
from .source_contract import freeze_source, require_current_target

from ithute_customer_operations import storage as m
from ithute_shared.login.organisations import organisations
from .target_contract import require_history_store, require_owner_store

from .customer_history import require_events, require_inactive, require_no_approval
from .customer_source import APPLICATION, require_source


@dataclass(frozen=True, repr=False)
class PendingV1:
    tenant: UUID
    applicant: UUID
    membership: UUID
    profile: UUID
    company: str
    plan: str
    created: datetime

    def check(self):
        if not all(
            isinstance(key, UUID) and key.int
            for key in (self.tenant, self.applicant, self.membership, self.profile)
        ):
            raise ValueError("Invalid application identifiers")
        if (
            not isinstance(self.company, str)
            or not 2 <= len(self.company) <= 150
            or self.company != self.company.strip()
            or not isinstance(self.plan, str)
            or not 2 <= len(self.plan) <= 50
            or self.plan != self.plan.strip().lower()
            or not isinstance(self.created, datetime)
            or self.created.utcoffset() is None
        ):
            raise ValueError("Invalid pending application")


def snapshot(source, approved: PendingV1):
    """One reviewed applicant only. Never infer an owner from the oldest membership."""
    if not isinstance(approved, PendingV1):
        raise ValueError("Expected an approved pending application")
    approved.check()
    with source.connect() as db, db.begin():
        freeze_source(db)
        require_source(db, APPLICATION)
        rows = db.execute(
            text("""
            SELECT t.id, a.user_id, a.id, p.id, t.name, t.requested_plan_code,
                   t.created_at, (a.status = 'active' AND u.is_active IS TRUE
                       AND u.created_at = t.created_at AND a.created_at = t.created_at) AS original_admin
            FROM public.tenants t
            JOIN public.tenant_memberships a ON a.tenant_id = t.id
            JOIN public.customer_profiles p ON p.tenant_id = t.id
            LEFT JOIN public.users u ON u.id = a.user_id
            WHERE t.id = :tenant AND a.role = 'tenant_admin'
              AND t.status = 'active' AND t.requires_approval IS TRUE
              AND t.approved_at IS NULL AND t.approved_by_user_id IS NULL
              AND t.rejected_at IS NULL AND t.rejection_reason IS NULL
            LIMIT 2
        """),
            {"tenant": approved.tenant},
        ).all()
    if len(rows) != 1 or rows[0].original_admin is not True:
        raise ValueError("Missing, ambiguous or inactive application ownership")
    result = PendingV1(*rows[0][:-1])
    result.check()
    if result != approved:
        raise ValueError("Application does not match approved snapshot")
    return result


def stage(db, batch, approved, *, apply=False, operator=None):
    """No approval, plan creation, trial, notification, identity change or commit."""
    require_current_target(db)
    if not isinstance(batch, PendingV1) or batch != approved:
        raise ValueError("Expected exact approved pending application")
    batch.check()
    if (
        not db.in_transaction()
        or type(apply) is not bool
        or (
            apply
            and (
                not isinstance(operator, UUID)
                or not operator.int
                or operator == batch.applicant
            )
        )
    ):
        raise ValueError("Expected a transaction and separate apply operator")

    def read(query):
        return db.execute(query.with_for_update() if apply else query)

    require_owner_store(db, "customer_operations", m.Account.__table__, apply=apply)
    require_history_store(
        db,
        m.CustomerProfile.__table__,
        m.Application.__table__,
        m.TrialRequest.__table__,
        m.AuditLog.__table__,
        apply=apply,
    )
    tenant = batch.tenant
    org = read(
        select(organisations.c.name, organisations.c.active).where(
            organisations.c.tenant == str(tenant)
        )
    ).one_or_none()
    if org != (batch.company, False):
        raise ValueError("Matching inactive organisation required")
    if (
        read(
            select(m.Account.tenant_id).where(m.Account.tenant_id == tenant)
        ).scalar_one_or_none()
        != tenant
    ):
        raise ValueError("Missing customer account")
    require_inactive(db, tenant, (batch.applicant,), apply=apply)
    require_no_approval(db, tenant, apply=apply)
    if (
        read(
            select(m.CustomerProfile.id).where(m.CustomerProfile.tenant_id == tenant)
        ).scalar_one_or_none()
        != batch.profile
    ):
        raise ValueError("Profile does not belong to applicant organisation")
    if read(
        select(m.TrialRequest.tenant_id).where(m.TrialRequest.tenant_id == tenant)
    ).first():
        raise ValueError("Trial already exists")

    table = m.Application.__table__
    values = dict(
        tenant_id=tenant,
        applicant=batch.applicant,
        company_name=batch.company,
        plan_code=batch.plan,
        status="pending",
        reviewer=None,
        reason=None,
        created_at=batch.created,
        decided_at=None,
    )

    def matches():
        row = (
            read(select(table).where(table.c.tenant_id == tenant))
            .mappings()
            .one_or_none()
        )
        if row is not None and dict(row) != values:
            raise ValueError("Existing application conflict")
        require_events(
            read,
            "seed.application.pending.v1",
            "application",
            {tenant: tenant},
            {tenant} if row is not None else set(),
            participants=(batch.applicant,),
            operator=operator if apply else None,
        )
        return row is not None

    existing = matches()
    if apply and not existing:
        with db.begin_nested():
            db.execute(table.insert().values(**values))
            db.execute(
                m.AuditLog.__table__.insert().values(
                    tenant_id=tenant,
                    actor_user_id=operator,
                    action="seed.application.pending.v1",
                    resource_type="application",
                    resource_id=str(tenant),
                )
            )
            if not matches():
                raise ValueError("Application reconciliation failed")
    return dict(source=1, matching=int(existing), inserted=int(apply and not existing))
