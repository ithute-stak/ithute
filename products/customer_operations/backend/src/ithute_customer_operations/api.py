from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import UUID, uuid5
import json
from typing import Literal
from fastapi import Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, model_validator, ConfigDict, UUID4
from ithute_shared import ProductSession
from sqlalchemy import func, select
from . import storage as m
from .storage import (
    SupportTicketPriority,
    SupportTicketStatus,
    ServiceIncidentImpact,
    ServiceIncidentStatus,
)
from .service import (
    submit,
    application,
    decide,
    link,
    scoped_row,
    audit,
    reviewed_status,
)
from .profiles import ProfileUpdate
from .application_request import status as applicant_status, submit_reviewed
from . import profile_review
from .desk import CustomerDesk, _profile_out, _ticket_out
from .ticket_request import creation_identity, reviewed_fields, ticket_identity
from .ticket_conversation import (
    ACTIONS as CONVERSATION_ACTIONS, audit_identity, message_identity,
    permitted_actions, result_status, review_token, role_for,
)


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Apply(Input):
    company_name: str = Field(min_length=2, max_length=150)
    plan_code: str = Field(min_length=2, max_length=50)
    terms_accepted: bool


class ReviewedApplicationRequest(Apply):
    terms_accepted: bool = Field(strict=True)

    @model_validator(mode="after")
    def normalize_plan(self):
        self.plan_code = self.plan_code.lower()
        if not 2 <= len(self.plan_code) <= 50:
            raise ValueError("Invalid normalized plan code")
        return self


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


class ReviewedTicketRequest(TicketCreate):
    request_id: UUID4

    @model_validator(mode="after")
    def normalized_category(self):
        if not 2 <= len(self.category.lower()) <= 80:
            raise ValueError("Invalid normalized category")
        return self


class TicketMessageCreate(Input):
    body: str = Field(min_length=1, max_length=20_000)


class ReviewedConversation(Input):
    ticket_number: str = Field(pattern=r"^MD-[0-9]{8}-[0-9A-F]{8}$")
    request_id: UUID4
    review_token: str = Field(pattern=r"^[a-f0-9]{64}$")
    action: Literal["reply", "resolve", "reopen"]
    body: str = Field(min_length=1, max_length=20_000)


class TicketUpdate(Input):
    status: SupportTicketStatus | None = None
    priority: SupportTicketPriority | None = None
    assigned_to_user_id: UUID | None = None


class Assignment(Input):
    tenant_id: UUID
    ticket_id: UUID
    ticket_number: str = Field(pattern=r"^MD-[0-9]{8}-[0-9A-F]{8}$")
    staff_id: UUID
    priority: SupportTicketPriority
    revision: int = Field(strict=True, gt=0)
    messages: int = Field(strict=True, ge=0)


def claim_event_id(reviewed: Assignment) -> UUID:
    """Bind the existing immutable audit identifier to the exact new claim review.

    This is a versioned record identity, not a credential or authorization proof.
    Legacy random audit identifiers are preserved and not presented as exact reviews.
    """
    canonical = json.dumps(
        reviewed.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
    )
    return uuid5(reviewed.ticket_id, "customer_operations.ticket_claim.v1:" + canonical)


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

    def scoped(permission, write=False, *, require_read=False, consistent=False, conversation=False):
        def session(
            response: Response,
            grant: ProductSession = Depends(access.require(permission)),
        ):
            response.headers["Cache-Control"] = "private, no-store"
            if require_read and (
                "customer.read" not in grant.permissions
                or (
                    access.licenses is not None
                    and not access.licenses.permits(grant.tenant, "customer.read")
                )
            ):
                raise HTTPException(403, "Customer read access required")
            try:
                tenant = UUID(grant.tenant)
                actor = SimpleNamespace(
                    id=UUID(grant.subject),
                    is_platform_owner="platform.owner" in grant.permissions,
                )
            except ValueError:
                raise HTTPException(403, "Invalid customer identity") from None
            if conversation:
                actor.conversation_staff = actor.is_platform_owner and (
                    access.licenses is None
                    or access.licenses.permits(grant.tenant, "platform.owner")
                )
            with service.sessions() as db:
                query = select(m.Account).where(m.Account.tenant_id == tenant)
                if write:
                    query = query.with_for_update()
                elif consistent:
                    # Decision writers serialize on the same tenant account.
                    query = query.with_for_update(read=True)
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

    # The applicant-specific status is GET-only and can be recovered after
    # an unavailable POST, even when the plan adapter is unavailable.
    @app.get(root + "/application/request")
    def request_status(scope=scoped("customer.apply", require_read=True, consistent=True)):
        return applicant_status(scope)

    @app.post(root + "/application/request")
    def request_application(payload: ReviewedApplicationRequest,
                            scope=scoped("customer.apply", True, require_read=True)):
        return submit_reviewed(service, scope, payload)

    @app.get(root + "/application")
    def status(scope=read):
        return application(scope)

    @app.put(root + "/application/decision")
    def decision(payload: Decision, scope=owner):
        return decide(service, scope, payload)

    review_read = scoped("platform.owner", require_read=True, consistent=True)
    review_write = scoped("platform.owner", True, require_read=True)

    @app.get(root + "/application/review")
    def review(scope=review_read):
        receipt = reviewed_status(scope)
        if receipt["status"] != "pending":
            return {"status": receipt["status"], "tenant_id": scope[1]}
        receipt.pop("reviewed_by_me")
        try:
            receipt["trial_days"] = service.available(scope[1], receipt["plan_code"])
        except HTTPException as exc:
            if exc.status_code not in (409, 503):
                raise
        return receipt

    @app.get(root + "/application/review/status")
    def review_status(scope=review_read):
        return reviewed_status(scope)

    @app.post(root + "/application/review")
    def reviewed(payload: ReviewedDecision, scope=review_write):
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

    @app.get(root + "/profile/review")
    def review_profile(scope=scoped("billing.manage", require_read=True, consistent=True)):
        return profile_review.view(scope)

    @app.get(root + "/profile/review/receipt")
    def recover_profile(request_id: UUID4,
                        scope=scoped("billing.manage", require_read=True, consistent=True)):
        return profile_review.receipt(scope, request_id)

    @app.post(root + "/profile/review")
    def save_profile(payload: profile_review.ProfileReview,
                     scope=scoped("billing.manage", True, require_read=True)):
        return profile_review.update(scope, payload)

    @app.patch(root + "/profile")
    def update(payload: ProfileUpdate, scope=scoped("billing.manage", True)):
        db, tenant, actor = scope
        return desk.update_customer_profile(tenant, payload, db, actor)

    @app.post(tickets, status_code=201)
    def create(payload: TicketCreate, scope=member):
        db, tenant, actor = scope
        return desk.create_support_ticket(tenant, payload, db, actor)

    # A separate customer-facing flow; the legacy ticket routes and payloads
    # remain unchanged. Every writer takes the existing tenant account lock.
    request_path = root + "/ticket-request"
    request_read = scoped("customer.read", consistent=True)

    def request_receipt(scope, reference):
        db, tenant, actor = scope
        key = ticket_identity(tenant, actor.id, reference)
        ticket = db.get(m.SupportTicket, key)
        if ticket is None or (ticket.tenant_id, ticket.created_by_user_id) != (tenant, actor.id):
            raise HTTPException(404, "Support request not found")
        # Mutable priority/status may change after creation. Recover the
        # immutable original reviewed priority from the exact creation event,
        # not from the current ticket or a legacy random audit identifier.
        matches = []
        for priority in SupportTicketPriority:
            fields = reviewed_fields(ticket.subject, ticket.category, ticket.description, priority.value)
            event = db.get(m.AuditLog, creation_identity(key, ticket.ticket_number, fields))
            if event is not None and (
                event.tenant_id, event.actor_user_id, event.action,
                event.resource_type, event.resource_id
            ) == (tenant, actor.id, "support.ticket.create", "support_ticket", str(key)):
                matches.append(dict(fields, audit_id=event.id))
        if len(matches) != 1:
            raise HTTPException(409, "Exact support request receipt unavailable")
        return dict(
            **matches[0], request_id=reference, tenant_id=tenant, requester_id=actor.id,
            ticket_id=key, ticket_number=ticket.ticket_number, created=True,
        )

    @app.get(request_path + "/receipt")
    def recorded_request(request_id: UUID, scope=request_read):
        return request_receipt(scope, request_id)

    @app.post(request_path)
    def create_reviewed_request(payload: ReviewedTicketRequest, scope=member):
        db, tenant, actor = scope
        key = ticket_identity(tenant, actor.id, payload.request_id)
        fields = reviewed_fields(
            payload.subject, payload.category, payload.description, payload.priority.value
        )
        if db.get(m.SupportTicket, key) is not None:
            recorded = request_receipt(scope, payload.request_id)
            if any(recorded[k] != v for k, v in fields.items()):
                raise HTTPException(409, "Request reference already used for different details")
            return recorded
        saved = desk.create_support_ticket(tenant, payload, db, actor, reviewed_id=key)
        audit_id = creation_identity(key, saved["ticket_number"], fields)
        return dict(
            **fields, request_id=payload.request_id, tenant_id=tenant, requester_id=actor.id,
            ticket_id=key, ticket_number=saved["ticket_number"], audit_id=audit_id, created=True,
        )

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

    def require_staff(tenant, subject):
        try:
            valid = service.staff(tenant, subject)
        except OSError:
            raise HTTPException(503, "Staff directory unavailable") from None
        if valid is not True:
            raise HTTPException(409, "Invalid support assignment")

    claim = root + "/ticket-assignment"
    staff_scope = scoped("platform.owner", True, require_read=True)

    def ticket_by_number(scope, number, *, lock=False):
        db, tenant, _ = scope
        query = select(m.SupportTicket).where(
            m.SupportTicket.tenant_id == tenant,
            m.SupportTicket.ticket_number == number,
        )
        ticket = db.scalar(query.with_for_update() if lock else query)
        if ticket is None:
            raise HTTPException(404, "Support ticket not found")
        return ticket

    def claim_snapshot(scope, ticket, *, already_claimed=False):
        db, tenant, actor = scope
        revision = db.scalar(
            select(func.count())
            .select_from(m.AuditLog)
            .where(
                m.AuditLog.tenant_id == tenant,
                m.AuditLog.resource_type == "support_ticket",
                m.AuditLog.resource_id == str(ticket.id),
            )
        ) - int(already_claimed)
        if revision < 1:
            raise HTTPException(409, "Ticket history unavailable")
        messages = db.scalar(
            select(func.count())
            .select_from(m.SupportTicketMessage)
            .where(m.SupportTicketMessage.ticket_id == ticket.id)
        )
        return Assignment(
            tenant_id=tenant, ticket_id=ticket.id,
            ticket_number=ticket.ticket_number, staff_id=actor.id,
            priority=ticket.priority, revision=revision, messages=messages,
        )

    def candidate(scope, number):
        # All ticket writers serialize on the tenant account. Review changes
        # include notes, new replies and an assignment followed by removal.
        ticket = ticket_by_number(scope, number, lock=True)
        if (
            ticket.status != SupportTicketStatus.open
            or ticket.assigned_to_user_id is not None
            or ticket.closed_at is not None
        ):
            raise HTTPException(409, "Ticket unavailable for assignment")
        require_staff(scope[1], scope[2].id)
        return ticket, claim_snapshot(scope, ticket)

    @app.get(claim + "/receipt")
    def recorded_claim(
        number: str = Query(pattern=r"^MD-[0-9]{8}-[0-9A-F]{8}$"),
        scope=review_read,
    ):
        # Shared tenant lock excludes every ticket writer until the proof has
        # been read. No directory call and no retry of the original mutation.
        db, tenant, actor = scope
        ticket = ticket_by_number(scope, number)
        if (
            ticket.assigned_to_user_id != actor.id
            or ticket.status != SupportTicketStatus.open
            or ticket.closed_at is not None
        ):
            raise HTTPException(409, "Exact claim receipt unavailable")
        reviewed = claim_snapshot(scope, ticket, already_claimed=True)
        event = db.get(m.AuditLog, claim_event_id(reviewed))
        if event is None or (
            event.tenant_id, event.actor_user_id, event.action,
            event.resource_type, event.resource_id
        ) != (tenant, actor.id, "support.ticket.claim", "support_ticket", str(ticket.id)):
            # A legacy assignment, intervening event or changed message count
            # never masquerades as an exact recovered review.
            raise HTTPException(409, "Exact claim receipt unavailable")
        return dict(**reviewed.model_dump(), audit_id=event.id, assigned=True)

    @app.get(claim)
    def review_assignment(
        number: str = Query(pattern=r"^MD-[0-9]{8}-[0-9A-F]{8}$"), scope=staff_scope
    ):
        return candidate(scope, number)[1]

    @app.post(claim)
    def assign(payload: Assignment, scope=staff_scope):
        db, tenant, actor = scope
        if payload.tenant_id != tenant or payload.staff_id != actor.id:
            raise HTTPException(403, "Assignment scope changed")
        ticket, reviewed = candidate(scope, payload.ticket_number)
        if reviewed != payload:
            raise HTTPException(409, "Ticket changed")
        ticket.assigned_to_user_id = actor.id
        event = m.AuditLog(
            id=claim_event_id(reviewed),
            tenant_id=tenant,
            actor_user_id=actor.id,
            action="support.ticket.claim",
            resource_type="support_ticket",
            resource_id=str(ticket.id),
        )
        db.add(event)
        db.flush()
        receipt = dict(**reviewed.model_dump(), audit_id=event.id, assigned=True)
        db.commit()
        return receipt

    # Additive operator conversation. Legacy ticket endpoints remain intact.
    # Every read takes the shared account lock; every write takes the exclusive
    # account lock already used by request creation, claims and legacy replies.
    conversation = root + "/ticket-conversation"
    conversation_read = scoped("customer.read", consistent=True, conversation=True)
    conversation_write = scoped("customer.read", True, conversation=True)

    def conversation_ticket(scope, number, *, lock=False):
        ticket = ticket_by_number(scope, number, lock=lock)
        actor = scope[2]
        role = role_for(ticket.created_by_user_id, ticket.assigned_to_user_id,
                        actor.id, actor.conversation_staff)
        if role is None:
            raise HTTPException(404, "Support conversation not found")
        return ticket, role

    def canonical_time(value):
        return value.astimezone(timezone.utc).isoformat() if value is not None else None

    def public_message(row):
        return dict(id=str(row.id), author_role=row.author_role,
                    body=row.body, created_at=canonical_time(row.created_at))

    def conversation_review(scope, ticket, role, *, offset=0):
        db, tenant, actor = scope
        # The audit revision also detects assignment/reversion. Legacy reply
        # writers update ticket.updated_at and insert a new public message.
        revision = db.scalar(select(func.count()).select_from(m.AuditLog).where(
            m.AuditLog.tenant_id == tenant, m.AuditLog.resource_type == "support_ticket",
            m.AuditLog.resource_id == str(ticket.id),
        ))
        if revision < 1:
            raise HTTPException(409, "Support conversation history unavailable")
        filters = (m.SupportTicketMessage.ticket_id == ticket.id,
                   m.SupportTicketMessage.is_internal.is_(False))
        total = db.scalar(select(func.count()).select_from(m.SupportTicketMessage).where(*filters))
        newest = select(m.SupportTicketMessage).where(*filters).order_by(
            m.SupportTicketMessage.created_at.desc(), m.SupportTicketMessage.id.desc()
        )
        # Preview and token always bind the newest page. Older messages are
        # immutable via the API; pagination never silently truncates history.
        latest = [public_message(row) for row in db.scalars(newest.limit(50))]
        page = latest if offset == 0 else [] if offset >= total else [
            public_message(row) for row in db.scalars(newest.offset(offset).limit(50))
        ]
        metadata = _ticket_out(ticket)
        for field in ("created_at", "updated_at", "closed_at"):
            metadata[field] = canonical_time(getattr(ticket,field))
        token = review_token(metadata, role, actor.id, revision,
                             {"count": total, "latest": latest})
        return dict(**metadata, role=role, actor_id=str(actor.id),
                    review_token=token, allowed_actions=permitted_actions(role, ticket.status.value),
                    messages=page, message_count=total,
                    next_offset=offset + len(page) if offset + len(page) < total else None)

    def conversation_receipt(scope, ticket, role, reference):
        db, tenant, actor = scope
        key = message_identity(ticket.id, tenant, actor.id, reference)
        message = db.get(m.SupportTicketMessage, key)
        if message is None:
            raise HTTPException(404, "Conversation receipt not found")
        if (message.ticket_id, message.author_user_id, message.author_role, message.is_internal) != (
            ticket.id, actor.id, role, False
        ):
            raise HTTPException(409, "Exact conversation receipt unavailable")
        matches = []
        for action in CONVERSATION_ACTIONS:
            try:
                status = result_status(role, action)
            except ValueError:
                continue
            event = db.get(m.AuditLog, audit_identity(key, role, action, message.body))
            if event is not None and (
                event.tenant_id, event.actor_user_id, event.action,
                event.resource_type, event.resource_id
            ) == (tenant, actor.id, f"support.ticket.conversation.{action}.v1",
                  "support_ticket", str(ticket.id)):
                matches.append((action, status, event.id))
        if len(matches) != 1:
            raise HTTPException(409, "Exact conversation receipt unavailable")
        action, status, event_id = matches[0]
        return dict(request_id=reference, ticket_number=ticket.ticket_number,
                    ticket_id=ticket.id, tenant_id=tenant, actor_id=actor.id,
                    message_id=key, audit_id=event_id, role=role, action=action,
                    body=message.body, result_status=status,
                    created_at=canonical_time(message.created_at), recorded=True)

    @app.get(conversation)
    def review_conversation(
        number: str = Query(pattern=r"^MD-[0-9]{8}-[0-9A-F]{8}$"),
        offset: int = Query(default=0, ge=0, le=2147483647),
        scope=conversation_read,
    ):
        ticket, role = conversation_ticket(scope, number)
        return conversation_review(scope, ticket, role, offset=offset)

    @app.get(conversation + "/receipt")
    def recorded_conversation(
        number: str = Query(pattern=r"^MD-[0-9]{8}-[0-9A-F]{8}$"),
        request_id: UUID4 = Query(), scope=conversation_read,
    ):
        ticket, role = conversation_ticket(scope, number)
        return conversation_receipt(scope, ticket, role, request_id)

    @app.post(conversation)
    def append_conversation(payload: ReviewedConversation, scope=conversation_write):
        db, tenant, actor = scope
        ticket, role = conversation_ticket(scope, payload.ticket_number, lock=True)
        key = message_identity(ticket.id, tenant, actor.id, payload.request_id)
        if db.get(m.SupportTicketMessage, key) is not None:
            receipt = conversation_receipt(scope, ticket, role, payload.request_id)
            if (receipt["action"], receipt["body"]) != (payload.action, payload.body):
                raise HTTPException(409, "Conversation reference already used for different details")
            return receipt
        reviewed = conversation_review(scope, ticket, role)
        if payload.review_token != reviewed["review_token"]:
            raise HTTPException(409, "Support conversation changed; review again")
        if payload.action not in reviewed["allowed_actions"]:
            raise HTTPException(409, "Conversation action unavailable")
        status = result_status(role, payload.action)
        now = datetime.now(timezone.utc)
        ticket.status = SupportTicketStatus(status)
        ticket.updated_at = now
        ticket.closed_at = now if status == "resolved" else None
        db.add(m.SupportTicketMessage(
            id=key, ticket_id=ticket.id, author_user_id=actor.id,
            author_role=role, body=payload.body, is_internal=False, created_at=now,
        ))
        db.add(m.AuditLog(
            id=audit_identity(key, role, payload.action, payload.body), tenant_id=tenant,
            actor_user_id=actor.id, action=f"support.ticket.conversation.{payload.action}.v1",
            resource_type="support_ticket", resource_id=str(ticket.id),
        ))
        db.flush()
        receipt = conversation_receipt(scope, ticket, role, payload.request_id)
        db.commit()
        return receipt

    @app.patch(tickets + "/{ticket_id}")
    def manage(ticket_id: UUID, payload: TicketUpdate, scope=owner):
        db, tenant, actor = scope
        scoped_row(scope, m.SupportTicket, ticket_id)
        if any(
            value is None and k != "assigned_to_user_id"
            for k, value in payload.model_dump(exclude_unset=True).items()
        ):
            raise HTTPException(422, "Invalid ticket update")
        if payload.assigned_to_user_id:
            require_staff(tenant, payload.assigned_to_user_id)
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
