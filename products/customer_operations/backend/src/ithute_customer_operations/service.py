from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from . import storage as m

# Compatibility default for existing plan adapters that omit the duration.
DEFAULT_TRIAL_DAYS = 14


@dataclass(frozen=True)
class Plan:
    tenant_id: UUID
    code: str
    active: bool
    subscribed: bool
    trial_days: int = DEFAULT_TRIAL_DAYS


@dataclass(frozen=True)
class ProductReference:
    tenant_id: UUID
    product: str
    reference: UUID


@dataclass(frozen=True)
class Customers:
    sessions: sessionmaker
    plan: Callable[[UUID, str], Plan | None]
    lookup: Callable[[UUID, str, UUID], ProductReference | None]
    staff: Callable[[UUID, UUID], bool]

    def available(self, tenant, code):
        try:
            plan = self.plan(tenant, code)
        except OSError:
            raise HTTPException(503, "Plan provider unavailable") from None
        days = getattr(plan, "trial_days", DEFAULT_TRIAL_DAYS)
        if (
            not plan
            or (plan.tenant_id, plan.code) != (tenant, code)
            or plan.active is not True
            or plan.subscribed is not False
            or type(days) is not int
            or not 1 <= days <= 2147483647
        ):
            raise HTTPException(409, "Requested plan unavailable or already subscribed")
        return days


def scoped_row(scope, model, key):
    db, tenant, _ = scope
    row = db.scalar(select(model).where(model.tenant_id == tenant, model.id == key))
    if not row:
        raise HTTPException(404, "Resource not found")
    return row


def audit(scope, action, kind, key):
    db, tenant, actor = scope
    db.add(
        m.AuditLog(
            tenant_id=tenant,
            actor_user_id=actor.id,
            action=action,
            resource_type=kind,
            resource_id=str(key),
        )
    )


def submit(service, scope, payload):
    db, tenant, actor = scope
    if not payload.terms_accepted:
        raise HTTPException(422, "Terms must be accepted")
    if db.get(m.Application, tenant):
        raise HTTPException(409, "Already applied")
    code = payload.plan_code.strip().lower()
    service.available(tenant, code)
    application = m.Application(
        tenant_id=tenant,
        applicant=actor.id,
        company_name=payload.company_name.strip(),
        plan_code=code,
    )
    db.add(application)
    audit(scope, "customer.application.create", "application", tenant)
    db.commit()
    return {"status": "pending", "tenant_id": tenant}


def application(scope):
    db, tenant, actor = scope
    row = db.get(m.Application, tenant)
    if row is None or not (actor.is_platform_owner or row.applicant == actor.id):
        raise HTTPException(404, "Application not found")
    return row


def application_events(db, tenant):
    audit_log = m.AuditLog
    return db.scalars(
        select(audit_log)
        .where(
            audit_log.tenant_id == tenant,
            (audit_log.resource_type == "application")
            | audit_log.action.startswith("customer.application."),
        )
        .limit(3)
    )


def application_history(db, tenant, row):
    """Return the original creation event and reconciled local trial, if any."""
    conflict = HTTPException(409, "Application history needs independent review")
    trial = db.get(m.TrialRequest, tenant)
    expected = {"customer.application.create": row.applicant}
    if row.status == "pending":
        if any(
            v is not None for v in (row.reviewer, row.decided_at, row.reason, trial)
        ):
            raise conflict
    elif row.status in ("approved", "rejected"):
        if (
            not row.reviewer
            or row.reviewer == row.applicant
            or row.decided_at is None
            or row.decided_at < row.created_at
        ):
            raise conflict
        if row.status == "approved":
            if (
                row.reason is not None
                or not trial
                or trial.plan_code != row.plan_code
                or not 1 <= trial.period_days <= 2147483647
            ):
                raise conflict
        elif trial or not row.reason or not 3 <= len(row.reason.strip()) <= 500:
            raise conflict
        expected["customer.application." + row.status] = row.reviewer
    else:
        raise conflict

    # Inspect only this tenant. A missing, duplicate or unrelated event invalidates
    # the comparison even if the decision and trial fields look consistent.
    creation = None
    for event in application_events(db, tenant):
        if (
            event.resource_type != "application"
            or event.resource_id != str(tenant)
            or event.actor_user_id != expected.pop(event.action, None)
        ):
            raise conflict
        if event.action == "customer.application.create":
            creation = event
    if expected or creation is None:
        raise conflict
    return trial, creation


def reviewed_status(scope):
    """Observe only the local application, recorded trial and original decisions."""
    db, tenant, actor = scope
    if not actor.is_platform_owner:
        raise HTTPException(403, "Owner review required")
    row = application(scope)
    if row.applicant == actor.id:
        raise HTTPException(403, "Independent reviewer required")
    trial, _ = application_history(db, tenant, row)
    return dict(
        status=row.status,
        tenant_id=tenant,
        applicant=row.applicant,
        company_name=row.company_name,
        plan_code=row.plan_code,
        created_at=row.created_at,
        trial_days=trial.period_days if trial else None,
        reviewed_by_me=row.reviewer == actor.id,
    )


def decide(service, scope, payload, *, expected=None):
    db, tenant, actor = scope
    row = application(scope)
    if row.applicant == actor.id:
        raise HTTPException(403, "Independent reviewer required")
    if expected is not None:
        # Validate the same receipt as the read path under the account write lock.
        receipt = reviewed_status(scope)
        if receipt["status"] != "pending" and not receipt["reviewed_by_me"]:
            raise HTTPException(409, "Application already decided")
    if expected is not None and (
        tenant,
        row.applicant,
        row.company_name,
        row.plan_code,
        row.created_at,
    ) != (
        expected.tenant_id,
        expected.applicant,
        expected.company_name,
        expected.plan_code,
        expected.created_at,
    ):
        raise HTTPException(409, "Application details changed")
    if row.status != "pending":
        if (row.status, row.reason) != (payload.status, payload.reason):
            raise HTTPException(409, "Application already decided")
        if expected is not None and row.status == "approved":
            trial = db.get(m.TrialRequest, tenant)
            if not trial or (trial.period_days, trial.plan_code) != (
                expected.trial_days,
                row.plan_code,
            ):
                raise HTTPException(409, "Trial terms changed")
        return {"status": row.status}
    if payload.status == "approved":
        days = service.available(tenant, row.plan_code)
        if expected is not None and expected.trial_days != days:
            raise HTTPException(409, "Trial terms changed")
        db.add(
            m.TrialRequest(tenant_id=tenant, plan_code=row.plan_code, period_days=days)
        )
    row.status = payload.status
    row.reason = payload.reason
    row.reviewer = actor.id
    row.decided_at = datetime.now(timezone.utc)
    db.add(
        m.Notification(
            tenant_id=tenant,
            user_id=row.applicant,
            category="onboarding",
            title="Application reviewed",
            message=f"Application {row.status}",
        )
    )
    audit(scope, "customer.application." + row.status, "application", tenant)
    db.commit()
    return {"status": row.status}


def link(service, scope, ticket_id, payload):
    db, tenant, actor = scope
    scoped_row(scope, m.SupportTicket, ticket_id)
    expected = ProductReference(tenant, payload.product, payload.reference)
    if service.lookup(tenant, payload.product, payload.reference) != expected:
        raise HTTPException(404, "Product reference not found")
    existing = db.get(m.TicketContext, ticket_id)
    if existing:
        if (existing.product, existing.reference) != (
            payload.product,
            payload.reference,
        ):
            raise HTTPException(409, "Ticket already linked")
    else:
        db.add(
            m.TicketContext(
                ticket_id=ticket_id,
                product=payload.product,
                reference=payload.reference,
                linked_by=actor.id,
            )
        )
        audit(scope, "support.context.link", "support_ticket", ticket_id)
        db.commit()
    return {
        "ticket_id": ticket_id,
        "product": payload.product,
        "reference": payload.reference,
    }
