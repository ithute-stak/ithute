from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from . import storage as m


@dataclass(frozen=True)
class Plan:
    tenant_id: UUID
    code: str
    active: bool
    subscribed: bool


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
        plan = self.plan(tenant, code)
        if (
            not plan
            or (plan.tenant_id, plan.code) != (tenant, code)
            or plan.active is not True
            or plan.subscribed is not False
        ):
            raise HTTPException(409, "Requested plan unavailable or already subscribed")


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


def decide(service, scope, payload):
    db, tenant, actor = scope
    row = application(scope)
    if row.applicant == actor.id:
        raise HTTPException(403, "Independent reviewer required")
    if row.status != "pending":
        if (row.status, row.reason) != (payload.status, payload.reason):
            raise HTTPException(409, "Application already decided")
        return {"status": row.status}
    if payload.status == "approved":
        service.available(tenant, row.plan_code)
        db.add(
            m.TrialRequest(tenant_id=tenant, plan_code=row.plan_code, period_days=14)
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
