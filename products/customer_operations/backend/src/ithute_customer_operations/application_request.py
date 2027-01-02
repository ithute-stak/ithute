"""Applicant-owned standalone onboarding, using the existing application store.

The original create event binds immutable reviewed request fields. No trial,
subscription, credential or notification is created on submission. The existing
independent approval workflow remains the only route to a pending trial request.
"""
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from . import storage as m
from .service import application_events, application_history
from .application_identity import creation_reference


def status(scope):
    db, tenant, actor = scope
    row = db.get(m.Application, tenant)
    if row is None:
        if db.get(m.TrialRequest, tenant) is not None or next(iter(application_events(db, tenant)), None):
            raise HTTPException(409, "Application history needs independent review")
        return dict(status="not_submitted", tenant_id=tenant, applicant=actor.id)
    if row.applicant != actor.id:
        raise HTTPException(404, "Application not found")
    trial, event = application_history(db, tenant, row)
    verified = event.id == creation_reference(
        tenant, actor.id, row.company_name, row.plan_code
    )
    return dict(
        status=row.status, tenant_id=tenant, applicant=actor.id,
        company_name=row.company_name, plan_code=row.plan_code,
        created_at=row.created_at, decided_at=row.decided_at,
        reason=row.reason, trial_days=trial.period_days if trial else None,
        submission_reference=event.id if verified else None,
        submission_verified=verified,
    )


def submit_reviewed(service, scope, payload):
    db, tenant, actor = scope
    if payload.terms_accepted is not True:
        raise HTTPException(422, "Terms must be accepted")
    company, plan = payload.company_name, payload.plan_code
    # All application writes are serialized through the existing account lock.
    previous = status(scope)
    if previous["status"] != "not_submitted":
        if (not previous["submission_verified"]
                or (previous["company_name"], previous["plan_code"]) != (company, plan)):
            raise HTTPException(409, "An application already exists; review its recorded status")
        return previous
    service.available(tenant, plan)
    event = m.AuditLog(
        id=creation_reference(tenant, actor.id, company, plan),
        tenant_id=tenant, actor_user_id=actor.id,
        action="customer.application.create", resource_type="application",
        resource_id=str(tenant),
    )
    try:
        db.add(m.Application(tenant_id=tenant, applicant=actor.id,
                             company_name=company, plan_code=plan))
        db.add(event)
        db.flush()
        receipt = status(scope)
        if not receipt["submission_verified"] or receipt["status"] != "pending":
            db.rollback()
            raise HTTPException(409, "Application history needs independent review")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Application conflicts with stored history") from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Submission unconfirmed; check the recorded application") from None
    return receipt
