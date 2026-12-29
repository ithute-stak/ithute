from datetime import datetime
from types import SimpleNamespace
from uuid import UUID
from typing import Literal
from fastapi import Depends, HTTPException, Response
from pydantic import BaseModel, Field, model_validator, ConfigDict
from ithute_shared import ProductSession
from sqlalchemy import select
from . import storage as m
from .storage import (
    SupportTicketPriority,
    SupportTicketStatus,
    ServiceIncidentImpact,
    ServiceIncidentStatus,
)
from .service import submit, application, decide, link, scoped_row, audit
from .profiles import ProfileUpdate
from .desk import CustomerDesk, _profile_out


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Apply(Input):
    company_name: str = Field(min_length=2, max_length=150)
    plan_code: str = Field(min_length=2, max_length=50)
    terms_accepted: bool


class Decision(Input):
    status: Literal["approved", "rejected"]
    reason: str | None = Field(None, min_length=3, max_length=500)

    @model_validator(mode="after")
    def reason_required(self):
        if (self.status == "rejected") != (self.reason is not None):
            raise ValueError("A reason is required only for rejection")
        return self


class ReviewedDecision(Decision):
    tenant_id: UUID
    applicant: UUID
    company_name: str = Field(min_length=2, max_length=150)
    plan_code: str = Field(min_length=2, max_length=50)
    created_at: datetime
    trial_days: int | None = Field(default=None, strict=True, ge=1, le=2147483647)

    @model_validator(mode="after")
    def check_duration(self):
        if (self.status == "approved") != (self.trial_days is not None):
            raise ValueError("Confirm the current trial length only for approval")
        return self


class Link(Input):
    product: str = Field(pattern=r"^[a-z][a-z0-9_]{0,79}$")
    reference: UUID


class TicketCreate(Input):
    subject: str = Field(min_length=4, max_length=200)
    category: str = Field(default="general", min_length=2, max_length=80)
    description: str = Field(min_length=10, max_length=20_000)
    priority: SupportTicketPriority = SupportTicketPriority.normal


class TicketMessageCreate(Input):
    body: str = Field(min_length=1, max_length=20_000)


class TicketUpdate(Input):
    status: SupportTicketStatus | None = None
    priority: SupportTicketPriority | None = None
    assigned_to_user_id: UUID | None = None


class IncidentCreate(Input):
    title: str = Field(min_length=4, max_length=180)
    summary: str = Field(min_length=10, max_length=20_000)
    impact: ServiceIncidentImpact = ServiceIncidentImpact.minor


class IncidentUpdate(Input):
    title: str | None = Field(default=None, min_length=4, max_length=180)
    summary: str | None = Field(default=None, min_length=10, max_length=20_000)
    status: ServiceIncidentStatus | None = None
    impact: ServiceIncidentImpact | None = None


def install(app, access, service):
    root = "/api/v1/customer_operations/tenants/{tenant_id}"
    tickets = root + "/tickets"
    desk = CustomerDesk(m)

    def scoped(permission, write=False):
        def session(
            response: Response,
            grant: ProductSession = Depends(access.require(permission)),
        ):
            response.headers["Cache-Control"] = "private, no-store"
            try:
                tenant = UUID(grant.tenant)
                actor = SimpleNamespace(
                    id=UUID(grant.subject),
                    is_platform_owner="platform.owner" in grant.permissions,
                )
            except ValueError:
                raise HTTPException(403, "Invalid customer identity") from None
            with service.sessions() as db:
                query = select(m.Account).where(m.Account.tenant_id == tenant)
                if write:
                    query = query.with_for_update()
                if not db.scalar(query):
                    raise HTTPException(403, "Customer account required")
                yield db, tenant, actor

        return Depends(session)

    read = scoped("customer.read")
    member = scoped("customer.read", True)
    owner = scoped("platform.owner", True)

    @app.post(root + "/application", status_code=201)
    def apply(payload: Apply, scope=scoped("customer.apply", True)):
        return submit(service, scope, payload)

    @app.get(root + "/application")
    def status(scope=read):
        return application(scope)

    @app.put(root + "/application/decision")
    def decision(payload: Decision, scope=owner):
        return decide(service, scope, payload)

    @app.get(root + "/application/review")
    def review(scope=read):
        if not scope[2].is_platform_owner:
            raise HTTPException(403, "Owner review required")
        row = application(scope)
        if row.applicant == scope[2].id:
            raise HTTPException(403, "Independent reviewer required")
        if row.status != "pending":
            return {"status": row.status, "tenant_id": scope[1]}
        try:
            days = service.available(scope[1], row.plan_code)
        except HTTPException as exc:
            if exc.status_code not in (409, 503):
                raise
            days = None
        return dict(
            status=row.status,
            tenant_id=scope[1],
            applicant=row.applicant,
            company_name=row.company_name,
            plan_code=row.plan_code,
            created_at=row.created_at,
            trial_days=days,
        )

    @app.post(root + "/application/review")
    def reviewed(payload: ReviewedDecision, scope=owner):
        result = decide(service, scope, payload, expected=payload)
        return dict(
            **result,
            tenant_id=scope[1],
            applicant=payload.applicant,
            plan_code=payload.plan_code,
            trial_days=payload.trial_days,
        )

    @app.get(root + "/profile")
    def profile(scope=read):
        db, tenant, _ = scope
        row = db.scalar(
            select(m.CustomerProfile).where(m.CustomerProfile.tenant_id == tenant)
        )
        return _profile_out(
            row or m.CustomerProfile(tenant_id=tenant, country="Lesotho")
        )

    @app.patch(root + "/profile")
    def update(payload: ProfileUpdate, scope=scoped("billing.manage", True)):
        db, tenant, actor = scope
        return desk.update_customer_profile(tenant, payload, db, actor)

    @app.post(tickets, status_code=201)
    def create(payload: TicketCreate, scope=member):
        db, tenant, actor = scope
        return desk.create_support_ticket(tenant, payload, db, actor)

    @app.get(tickets)
    def listing(scope=read):
        db, tenant, actor = scope
        return desk.list_tenant_tickets(tenant, db, actor)

    @app.get(tickets + "/{ticket_id}")
    def detail(ticket_id: UUID, scope=read):
        db, tenant, actor = scope
        return desk.get_ticket(tenant, ticket_id, db, actor)

    @app.post(tickets + "/{ticket_id}/messages", status_code=201)
    def message(ticket_id: UUID, payload: TicketMessageCreate, scope=member):
        db, tenant, actor = scope
        ticket = scoped_row(scope, m.SupportTicket, ticket_id)
        if not actor.is_platform_owner:
            ticket.closed_at = None
        return desk.add_ticket_message(tenant, ticket_id, payload, db, actor)

    @app.post(tickets + "/{ticket_id}/notes", status_code=201)
    def note(ticket_id: UUID, payload: TicketMessageCreate, scope=owner):
        db, tenant, actor = scope
        scoped_row(scope, m.SupportTicket, ticket_id)
        db.add(
            m.SupportTicketMessage(
                ticket_id=ticket_id,
                author_user_id=actor.id,
                author_role="platform",
                is_internal=True,
                body=payload.body,
            )
        )
        audit(scope, "support.note.create", "support_ticket", ticket_id)
        db.commit()
        return {"created": True}

    @app.patch(tickets + "/{ticket_id}")
    def manage(ticket_id: UUID, payload: TicketUpdate, scope=owner):
        db, tenant, actor = scope
        scoped_row(scope, m.SupportTicket, ticket_id)
        if any(
            value is None and k != "assigned_to_user_id"
            for k, value in payload.model_dump(exclude_unset=True).items()
        ):
            raise HTTPException(422, "Invalid ticket update")
        if (
            payload.assigned_to_user_id
            and service.staff(tenant, payload.assigned_to_user_id) is not True
        ):
            raise HTTPException(409, "Invalid support assignment")
        return desk.update_support_ticket(ticket_id, payload, db, actor)

    @app.put(tickets + "/{ticket_id}/context")
    def context(ticket_id: UUID, payload: Link, scope=owner):
        return link(service, scope, ticket_id, payload)

    @app.get(tickets + "/{ticket_id}/context")
    def get_context(ticket_id: UUID, scope=scoped("platform.owner")):
        scoped_row(scope, m.SupportTicket, ticket_id)
        return scope[0].get(m.TicketContext, ticket_id)

    @app.get(root + "/notifications")
    def notifications(scope=read):
        db, tenant, actor = scope
        return desk.list_notifications(tenant, False, 200, db, actor)

    @app.post(root + "/notifications/{key}/read")
    def mark(key: UUID, scope=member):
        db, tenant, actor = scope
        return desk.read_notification(tenant, key, db, actor)

    @app.get(root + "/status")
    def incidents(scope=read):
        return desk.public_status(*scope[:2])

    @app.post(root + "/incidents", status_code=201)
    def incident(payload: IncidentCreate, scope=owner):
        db, tenant, actor = scope
        return desk.create_incident(payload, db, actor, tenant)

    @app.patch(root + "/incidents/{key}")
    def revise(key: UUID, payload: IncidentUpdate, scope=owner):
        scoped_row(scope, m.ServiceIncident, key)
        if None in payload.model_dump(exclude_unset=True).values():
            raise HTTPException(422, "Invalid incident update")
        return desk.update_incident(key, payload, scope[0], scope[2])
