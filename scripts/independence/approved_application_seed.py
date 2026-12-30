"""Read-only Phase 71 reconciliation for an original approved application and trial.

Never translate an existing subscription into a new trial request. This source
projection has no apply mode, target connection or provider dependency.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import text

from . import billing_plan_seed as plans
from .application_seed import PendingV1
from .canceled_subscription_seed import require_subscription_shape
from .customer_source import APPLICATION, require_source
from .source_contract import freeze_source, require_keys


@dataclass(frozen=True, repr=False)
class ApprovalV1:
    request: PendingV1
    submission: UUID
    reviewer: UUID
    subscription: UUID
    subscription_created: datetime
    approved_at: datetime
    start: datetime
    end: datetime
    period_days: int
    decision: UUID
    event_at: datetime
    cutoff: datetime
    plan_row: tuple

    def validate(self):
        a = self.request
        if type(a) is not PendingV1 or type(self.plan_row) is not tuple:
            raise ValueError("Expected original application and complete plan")
        a.check()
        plan = plans.validated_fields(self.plan_row)
        ids = (
            a.tenant,
            a.applicant,
            a.membership,
            a.profile,
            self.submission,
            self.reviewer,
            self.subscription,
            self.decision,
            plan["id"],
        )
        if (
            any(type(k) is not UUID or not k.int for k in ids)
            or len(set(ids)) != len(ids)
            or not a.company.isprintable()
            or not a.plan.isprintable()
            or plan["code"] != a.plan
            or not plan["name"].strip()
            or not plan["is_active"]
            or not plan["customer_visible"]
            or plan["lifecycle_state"] != "sellable"
            or plan["retired_at"] is not None
            or not plan["minimum_term_months"]
            or not plan["currency"].isascii()
            or len(plan["currency"]) != 3
            or not plan["currency"].isalpha()
            or not plan["currency"].isupper()
        ):
            raise ValueError("Invalid original parties or plan")
        # PostgreSQL now() records the transaction start. Billing commits before
        # the host writes its approval event in a second transaction.
        times = (
            plan["created_at"],
            plan["updated_at"],
            a.created,
            self.subscription_created,
            self.approved_at,
            self.start,
            self.event_at,
            self.cutoff,
            self.end,
        )
        if any(type(t) is not datetime or t.utcoffset() is None for t in times):
            raise ValueError("Original zoned times required")
        (
            created,
            updated,
            submitted,
            transaction,
            approval,
            start,
            event,
            cutoff,
            end,
        ) = (t.astimezone(timezone.utc) for t in times)
        duration = end - start
        if (
            not created
            <= updated
            <= submitted
            < transaction
            <= approval
            <= start
            <= event
            <= cutoff
            < end
            or type(self.period_days) is not int
            or self.period_days <= 0
            or (duration.days, duration.seconds, duration.microseconds)
            != (self.period_days, 0, 0)
        ):
            raise ValueError("Inconsistent original trial evidence")


def _application(db, evidence):
    a = evidence.request
    require_source(db, APPLICATION)
    db.execute(text("LOCK TABLE ONLY public.audit_logs IN ACCESS SHARE MODE"))
    require_keys(
        db,
        ("tenants", "audit_logs"),
        set(),
        {("tenants", "approved_by_user_id", "users")},
    )
    params = dict(
        tenant=a.tenant,
        resource=str(a.tenant),
        reviewer=evidence.reviewer,
        events=[evidence.submission, evidence.decision],
    )
    rows = db.execute(
        text("""
        SELECT t.name,t.requested_plan_code,t.created_at,p.id,m.id,m.user_id,t.approved_at,
               (m.status='active' AND m.created_at=t.created_at AND u.created_at=t.created_at
                AND u.is_active AND NOT u.is_platform_owner) AS original_applicant
        FROM public.tenants t
        JOIN public.customer_profiles p ON p.tenant_id=t.id
        JOIN public.tenant_memberships m ON m.tenant_id=t.id AND m.role='tenant_admin'
        JOIN public.users u ON u.id=m.user_id
        WHERE t.id=:tenant AND t.status='active' AND t.requires_approval IS FALSE
          AND t.approved_by_user_id=:reviewer AND t.rejected_at IS NULL AND t.rejection_reason IS NULL
          AND EXISTS (SELECT FROM public.users r WHERE r.id=:reviewer AND r.is_active
                      AND r.is_platform_owner AND r.created_at<=t.approved_at)
          AND NOT EXISTS (SELECT FROM public.tenant_memberships WHERE tenant_id=t.id AND user_id=:reviewer)
        LIMIT 2
    """),
        params,
    ).all()
    if rows != [
        (
            a.company,
            a.plan,
            a.created,
            a.profile,
            a.membership,
            a.applicant,
            evidence.approved_at,
            True,
        )
    ]:
        raise ValueError("Missing or conflicting approval ownership")
    events = db.execute(
        text("""
        SELECT id,tenant_id,actor_user_id,action,resource_type,resource_id,created_at,metadata_json IS NULL
        FROM public.audit_logs WHERE id=ANY(CAST(:events AS uuid[]))
            OR ((tenant_id=:tenant OR lower(resource_id)=:resource)
                AND action LIKE 'customer.application.%')
        ORDER BY created_at LIMIT 3
    """),
        params,
    ).all()
    if events != [
        (
            evidence.submission,
            a.tenant,
            a.applicant,
            "customer.application.create",
            "tenant",
            str(a.tenant),
            a.created,
            True,
        ),
        (
            evidence.decision,
            a.tenant,
            evidence.reviewer,
            "customer.application.approve",
            "tenant",
            str(a.tenant),
            evidence.event_at,
            True,
        ),
    ]:
        raise ValueError("Incomplete or ambiguous approval history")


def _trial(db, evidence):
    a = evidence.request
    require_subscription_shape(db, origin=True)
    plan = evidence.plan_row[plans.FIELDS.index("id")]
    if plans.read(db, plans.SOURCE, ((plan, a.plan),)) != (evidence.plan_row,):
        raise ValueError("Plan or commercial terms changed")
    params = dict(tenant=a.tenant, sub=evidence.subscription)
    # Do not read provider identifiers or event payloads into the projection.
    rows = db.execute(
        text("""
        SELECT id,tenant_id,plan_id,current_period_start,current_period_end,created_at,
            (status='trialing' AND provider='manual' AND NOT cancel_at_period_end
             AND updated_at=created_at AND base_plan_id IS NULL AND pending_plan_id IS NULL
             AND pending_plan_effective_at IS NULL AND provider_customer_id IS NULL
             AND provider_subscription_id IS NULL AND past_due_since IS NULL AND grace_ends_at IS NULL)
        FROM public.tenant_subscriptions WHERE tenant_id=:tenant OR id=:sub LIMIT 2
    """),
        params,
    ).all()
    if rows != [
        (
            evidence.subscription,
            a.tenant,
            plan,
            evidence.start,
            evidence.end,
            evidence.subscription_created,
            True,
        )
    ]:
        raise ValueError("Missing or changed original manual trial")
    if db.scalar(
        text("""
        SELECT EXISTS(SELECT FROM public.billing_invoices WHERE tenant_id=:tenant OR tenant_id IS NULL OR subscription_id=:sub)
            OR EXISTS(SELECT FROM public.billing_payment_events WHERE tenant_id=:tenant OR tenant_id IS NULL)
            OR EXISTS(SELECT FROM public.usage_snapshots WHERE tenant_id=:tenant OR tenant_id IS NULL)
    """),
        params,
    ):
        raise ValueError("Additional Billing history requires review")


def reconcile(source, evidence):
    """Return only aggregate matches for an independently reviewed private manifest."""
    if (
        type(evidence) is not ApprovalV1
        or source.dialect.name != "postgresql"
        or not source.hide_parameters
    ):
        raise ValueError("Private offline review required")
    evidence.validate()
    with source.connect() as db, db.begin():
        freeze_source(db)
        _application(db, evidence)
        _trial(db, evidence)
    return dict(applications=1, events=2, plans=1, subscriptions=1)
