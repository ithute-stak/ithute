from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy import or_
from .ticket_request import creation_identity, reviewed_fields


def _ticket_number() -> str:
    return f"MD-{datetime.now(timezone.utc):%Y%m%d}-{uuid4().hex[:8].upper()}"


def _incident_out(row) -> dict:
    return {
        "id": str(row.id),
        "title": row.title,
        "summary": row.summary,
        "status": row.status.value,
        "impact": row.impact.value,
        "started_at": row.started_at.isoformat() if row.started_at else None,
        "resolved_at": row.resolved_at.isoformat() if row.resolved_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _ticket_out(row) -> dict:
    return {
        "id": str(row.id),
        "ticket_number": row.ticket_number,
        "tenant_id": str(row.tenant_id),
        "created_by_user_id": str(row.created_by_user_id),
        "assigned_to_user_id": str(row.assigned_to_user_id)
        if row.assigned_to_user_id
        else None,
        "subject": row.subject,
        "category": row.category,
        "description": row.description,
        "status": row.status.value,
        "priority": row.priority.value,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "closed_at": row.closed_at.isoformat() if row.closed_at else None,
    }


def _profile_out(row) -> dict:
    return {
        "tenant_id": str(row.tenant_id),
        "billing_email": row.billing_email,
        "phone": row.phone,
        "address_line1": row.address_line1,
        "address_line2": row.address_line2,
        "city": row.city,
        "country": row.country,
        "company_registration_number": row.company_registration_number,
        "tax_number": row.tax_number,
    }


@dataclass(frozen=True)
class CustomerDesk:
    models: object

    def public_status(self, db, tenant_id=None):
        query = select(self.models.ServiceIncident)
        if tenant_id is not None:
            query = query.where(self.models.ServiceIncident.tenant_id == tenant_id)
        incidents = db.scalars(
            query.order_by(self.models.ServiceIncident.started_at.desc()).limit(20)
        ).all()
        active = [
            x
            for x in incidents
            if x.status != self.models.ServiceIncidentStatus.resolved
        ]
        overall = (
            "major_outage"
            if any(
                x.impact == self.models.ServiceIncidentImpact.critical for x in active
            )
            else "degraded"
            if any(x.impact == self.models.ServiceIncidentImpact.major for x in active)
            else "minor_issue"
            if active
            else "operational"
        )
        return {"status": overall, "incidents": [_incident_out(x) for x in incidents]}

    def get_customer_profile(self, tenant_id, db, current):
        row = db.scalar(
            select(self.models.CustomerProfile).where(
                self.models.CustomerProfile.tenant_id == tenant_id
            )
        )
        if row is None:
            row = self.models.CustomerProfile(tenant_id=tenant_id, country="Lesotho")
            db.add(row)
            db.commit()
            db.refresh(row)
        return _profile_out(row)

    def update_customer_profile(self, tenant_id, payload, db, current):
        row = db.scalar(
            select(self.models.CustomerProfile).where(
                self.models.CustomerProfile.tenant_id == tenant_id
            )
        ) or self.models.CustomerProfile(tenant_id=tenant_id)
        db.add(row)
        for key, value in payload.model_dump(exclude_unset=True).items():
            setattr(
                row,
                key,
                str(value) if key == "billing_email" and value is not None else value,
            )
        db.add(
            self.models.AuditLog(
                tenant_id=tenant_id,
                actor_user_id=current.id,
                action="customer.profile.update",
                resource_type="customer_profile",
                resource_id=str(tenant_id),
            )
        )
        db.commit()
        db.refresh(row)
        return _profile_out(row)

    def list_notifications(self, tenant_id, unread_only, limit, db, current):
        query = select(self.models.Notification).where(
            self.models.Notification.tenant_id == tenant_id,
            or_(
                self.models.Notification.user_id.is_(None),
                self.models.Notification.user_id == current.id,
            ),
        )
        if unread_only:
            query = query.where(self.models.Notification.read_at.is_(None))
        rows = db.scalars(
            query.order_by(self.models.Notification.created_at.desc()).limit(limit)
        ).all()
        return {
            "items": [
                {
                    "id": str(x.id),
                    "category": x.category,
                    "severity": x.severity,
                    "title": x.title,
                    "message": x.message,
                    "action_url": x.action_url,
                    "read_at": x.read_at.isoformat() if x.read_at else None,
                    "created_at": x.created_at.isoformat(),
                }
                for x in rows
            ]
        }

    def read_notification(self, tenant_id, notification_id, db, current):
        row = db.get(self.models.Notification, notification_id)
        if (
            row is None
            or row.tenant_id != tenant_id
            or (
                row.user_id is not None
                and row.user_id != current.id
                and not current.is_platform_owner
            )
        ):
            raise HTTPException(
                status_code=404, detail="self.models.Notification not found"
            )
        row.read_at = datetime.now(timezone.utc)
        db.commit()
        return {"read": True}

    def read_all_notifications(self, tenant_id, db, current):
        rows = db.scalars(
            select(self.models.Notification).where(
                self.models.Notification.tenant_id == tenant_id,
                or_(
                    self.models.Notification.user_id.is_(None),
                    self.models.Notification.user_id == current.id,
                ),
                self.models.Notification.read_at.is_(None),
            )
        ).all()
        now = datetime.now(timezone.utc)
        for row in rows:
            row.read_at = now
        db.commit()
        return {"updated": len(rows)}

    def create_support_ticket(self, tenant_id, payload, db, current, *, reviewed_id=None):
        # Existing callers retain the original random ID and audit behavior.
        # The explicitly reviewed route supplies a requester-scoped ID so an
        # unavailable committed reply can never create another ticket.
        ticket = self.models.SupportTicket(
            **({"id": reviewed_id} if reviewed_id is not None else {}),
            ticket_number=_ticket_number(),
            tenant_id=tenant_id,
            created_by_user_id=current.id,
            subject=payload.subject.strip(),
            category=payload.category.strip().lower(),
            description=payload.description.strip(),
            priority=payload.priority,
        )
        db.add(ticket)
        db.flush()
        db.add(
            self.models.Notification(
                tenant_id=tenant_id,
                user_id=current.id,
                category="support",
                severity="info",
                title=f"Support ticket {ticket.ticket_number} opened",
                message=ticket.subject,
                action_url="/support",
            )
        )
        creation = {}
        if reviewed_id is not None:
            fields = reviewed_fields(
                ticket.subject, ticket.category, ticket.description, ticket.priority.value
            )
            creation["id"] = creation_identity(ticket.id, ticket.ticket_number, fields)
        db.add(
            self.models.AuditLog(
                **creation,
                tenant_id=tenant_id,
                actor_user_id=current.id,
                action="support.ticket.create",
                resource_type="support_ticket",
                resource_id=str(ticket.id),
            )
        )
        db.commit()
        db.refresh(ticket)
        return _ticket_out(ticket)

    def list_tenant_tickets(self, tenant_id, db, current):
        rows = db.scalars(
            select(self.models.SupportTicket)
            .where(self.models.SupportTicket.tenant_id == tenant_id)
            .order_by(self.models.SupportTicket.created_at.desc())
            .limit(200)
        ).all()
        return {"items": [_ticket_out(x) for x in rows]}

    def get_ticket(self, tenant_id, ticket_id, db, current):
        ticket = db.get(self.models.SupportTicket, ticket_id)
        if ticket is None or ticket.tenant_id != tenant_id:
            raise HTTPException(status_code=404, detail="Support ticket not found")
        query = select(self.models.SupportTicketMessage).where(
            self.models.SupportTicketMessage.ticket_id == ticket.id
        )
        if not current.is_platform_owner:
            query = query.where(self.models.SupportTicketMessage.is_internal.is_(False))
        messages = db.scalars(
            query.order_by(self.models.SupportTicketMessage.created_at.asc())
        ).all()
        return {
            **_ticket_out(ticket),
            "messages": [
                {
                    "id": str(x.id),
                    "author_user_id": str(x.author_user_id)
                    if x.author_user_id
                    else None,
                    "author_role": x.author_role,
                    "body": x.body,
                    "is_internal": x.is_internal,
                    "created_at": x.created_at.isoformat(),
                }
                for x in messages
            ],
        }

    def add_ticket_message(self, tenant_id, ticket_id, payload, db, current):
        ticket = db.get(self.models.SupportTicket, ticket_id)
        if ticket is None or ticket.tenant_id != tenant_id:
            raise HTTPException(status_code=404, detail="Support ticket not found")
        message = self.models.SupportTicketMessage(
            ticket_id=ticket.id,
            author_user_id=current.id,
            author_role="platform" if current.is_platform_owner else "customer",
            body=payload.body.strip(),
            is_internal=False,
        )
        db.add(message)
        if not current.is_platform_owner:
            ticket.status = self.models.SupportTicketStatus.open
        ticket.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(message)
        return {"id": str(message.id), "created_at": message.created_at.isoformat()}

    def platform_support_queue(self, status, priority, db, current):
        query = select(self.models.SupportTicket)
        if status is not None:
            query = query.where(self.models.SupportTicket.status == status)
        if priority is not None:
            query = query.where(self.models.SupportTicket.priority == priority)
        rows = db.scalars(
            query.order_by(self.models.SupportTicket.created_at.desc()).limit(500)
        ).all()
        return {"items": [_ticket_out(x) for x in rows]}

    def update_support_ticket(self, ticket_id, payload, db, current):
        ticket = db.get(self.models.SupportTicket, ticket_id)
        if ticket is None:
            raise HTTPException(status_code=404, detail="Support ticket not found")
        for key, value in payload.model_dump(exclude_unset=True).items():
            setattr(ticket, key, value)
        if ticket.status in {
            self.models.SupportTicketStatus.resolved,
            self.models.SupportTicketStatus.closed,
        }:
            ticket.closed_at = ticket.closed_at or datetime.now(timezone.utc)
        elif payload.status is not None:
            ticket.closed_at = None
        db.add(
            self.models.AuditLog(
                tenant_id=ticket.tenant_id,
                actor_user_id=current.id,
                action="support.ticket.update",
                resource_type="support_ticket",
                resource_id=str(ticket.id),
            )
        )
        db.commit()
        db.refresh(ticket)
        return _ticket_out(ticket)

    def create_incident(self, payload, db, current, tenant_id=None):
        row = self.models.ServiceIncident(
            title=payload.title.strip(),
            summary=payload.summary.strip(),
            impact=payload.impact,
            created_by_user_id=current.id,
        )
        if tenant_id is not None:
            row.tenant_id = tenant_id
        db.add(row)
        db.commit()
        db.refresh(row)
        return _incident_out(row)

    def update_incident(self, incident_id, payload, db, current):
        row = db.get(self.models.ServiceIncident, incident_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Incident not found")
        for key, value in payload.model_dump(exclude_unset=True).items():
            setattr(row, key, value)
        if row.status == self.models.ServiceIncidentStatus.resolved:
            row.resolved_at = row.resolved_at or datetime.now(timezone.utc)
        elif payload.status is not None:
            row.resolved_at = None
        db.commit()
        db.refresh(row)
        return _incident_out(row)
