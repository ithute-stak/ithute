import re
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_platform_owner, require_tenant_membership, require_tenant_permission
from app.core.security import hash_password
from app.db.session import get_db
from app.models import (
    AuditLog, BillingInvoice, BillingPlan, CustomerProfile, Domain, InvoiceStatus, Mailbox,
    MembershipRole, Notification, ServiceIncident, ServiceIncidentImpact, ServiceIncidentStatus,
    SubscriptionStatus, SupportTicket, SupportTicketMessage, SupportTicketPriority,
    SupportTicketStatus, Tenant, TenantMembership, TenantSubscription, User,
)
from app.services.billing import assign_subscription, ensure_default_plans, generate_invoice

from app import models
from app.services.customer_operations_product import (
    CustomerDesk, ProfileUpdate, _ticket_number, _ticket_out, _profile_out, _incident_out,
)

_desk = CustomerDesk(models)
router = APIRouter(tags=["business"])


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")[:80]


class PublicSignup(BaseModel):
    company_name: str = Field(min_length=2, max_length=150)
    company_slug: str | None = Field(default=None, max_length=80)
    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    plan_code: str = Field(default="business", min_length=2, max_length=50)
    phone: str | None = Field(default=None, max_length=60)
    terms_accepted: bool

    @field_validator("company_slug")
    @classmethod
    def validate_slug(cls, value: str | None):
        if value is None:
            return value
        normalized = _slug(value)
        if not normalized:
            raise ValueError("company_slug must contain letters or numbers")
        return normalized


class TicketCreate(BaseModel):
    subject: str = Field(min_length=4, max_length=200)
    category: str = Field(default="general", min_length=2, max_length=80)
    description: str = Field(min_length=10, max_length=20_000)
    priority: SupportTicketPriority = SupportTicketPriority.normal


class TicketMessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=20_000)


class TicketUpdate(BaseModel):
    status: SupportTicketStatus | None = None
    priority: SupportTicketPriority | None = None
    assigned_to_user_id: UUID | None = None


class IncidentCreate(BaseModel):
    title: str = Field(min_length=4, max_length=180)
    summary: str = Field(min_length=10, max_length=20_000)
    impact: ServiceIncidentImpact = ServiceIncidentImpact.minor


class IncidentUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=4, max_length=180)
    summary: str | None = Field(default=None, min_length=10, max_length=20_000)
    status: ServiceIncidentStatus | None = None
    impact: ServiceIncidentImpact | None = None


class ManualPayment(BaseModel):
    reference: str = Field(min_length=2, max_length=160)


@router.post("/public/signup", status_code=201)
def public_signup(payload: PublicSignup, db: Session = Depends(get_db)):
    if not payload.terms_accepted:
        raise HTTPException(status_code=422, detail="Terms of Service and Acceptable Use Policy must be accepted")
    email = str(payload.email).strip().lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account already exists for this email")
    slug = payload.company_slug or _slug(payload.company_name)
    if not slug:
        raise HTTPException(status_code=422, detail="Unable to create a company slug")
    if db.scalar(select(Tenant).where(Tenant.slug == slug)):
        slug = f"{slug[:68]}-{uuid4().hex[:8]}"
    ensure_default_plans(db)
    plan = db.scalar(select(BillingPlan).where(BillingPlan.code == payload.plan_code.strip().lower(), BillingPlan.is_active.is_(True)))
    if plan is None:
        raise HTTPException(status_code=404, detail="Selected plan is unavailable")
    tenant = Tenant(name=payload.company_name.strip(), slug=slug)
    user = User(email=email, password_hash=hash_password(payload.password), full_name=payload.full_name.strip(), is_active=True)
    db.add_all([tenant, user]); db.flush()
    db.add(TenantMembership(tenant_id=tenant.id, user_id=user.id, role=MembershipRole.tenant_admin))
    db.add(CustomerProfile(tenant_id=tenant.id, billing_email=email, phone=payload.phone, country="Lesotho")); db.flush()
    subscription = assign_subscription(db, tenant.id, plan, SubscriptionStatus.trialing, period_days=14)
    db.add(Notification(tenant_id=tenant.id, user_id=user.id, category="onboarding", severity="success", title="Welcome to Mailbox DNS", message="Your 14-day trial is active. Add and verify your first domain to start provisioning mail and DNS.", action_url="/onboarding"))
    db.add(AuditLog(tenant_id=tenant.id, actor_user_id=user.id, action="customer.signup", resource_type="tenant", resource_id=str(tenant.id)))
    db.commit()
    return {"created": True, "tenant": {"id": str(tenant.id), "name": tenant.name, "slug": tenant.slug}, "user": {"id": str(user.id), "email": user.email, "full_name": user.full_name}, "subscription": {"plan": plan.code, "status": subscription.status.value, "trial_ends_at": subscription.current_period_end.isoformat()}, "login_url": "/login"}


@router.get("/public/status")
def public_status(db: Session = Depends(get_db)):
    return _desk.public_status(db)


@router.get("/tenants/{tenant_id}/customer-profile")
def get_customer_profile(tenant_id: UUID, db: Session = Depends(get_db), current: User = Depends(get_current_user)):
    if not current.is_platform_owner: require_tenant_membership(tenant_id, db, current)
    return _desk.get_customer_profile(tenant_id, db, current)


@router.patch("/tenants/{tenant_id}/customer-profile")
def update_customer_profile(tenant_id: UUID, payload: ProfileUpdate, db: Session = Depends(get_db), current: User = Depends(get_current_user)):
    require_tenant_permission(tenant_id, "billing.manage", db, current)
    return _desk.update_customer_profile(tenant_id, payload, db, current)


@router.get("/tenants/{tenant_id}/notifications")
def list_notifications(tenant_id: UUID, unread_only: bool = Query(default=False), limit: int = Query(default=50, ge=1, le=200), db: Session = Depends(get_db), current: User = Depends(get_current_user)):
    if not current.is_platform_owner: require_tenant_membership(tenant_id, db, current)
    return _desk.list_notifications(tenant_id, unread_only, limit, db, current)


@router.post("/tenants/{tenant_id}/notifications/{notification_id}/read")
def read_notification(tenant_id: UUID, notification_id: UUID, db: Session = Depends(get_db), current: User = Depends(get_current_user)):
    if not current.is_platform_owner: require_tenant_membership(tenant_id, db, current)
    return _desk.read_notification(tenant_id, notification_id, db, current)


@router.post("/tenants/{tenant_id}/notifications/read-all")
def read_all_notifications(tenant_id: UUID, db: Session = Depends(get_db), current: User = Depends(get_current_user)):
    if not current.is_platform_owner: require_tenant_membership(tenant_id, db, current)
    return _desk.read_all_notifications(tenant_id, db, current)


@router.post("/tenants/{tenant_id}/support/tickets", status_code=201)
def create_support_ticket(tenant_id: UUID, payload: TicketCreate, db: Session = Depends(get_db), current: User = Depends(get_current_user)):
    if not current.is_platform_owner: require_tenant_membership(tenant_id, db, current)
    return _desk.create_support_ticket(tenant_id, payload, db, current)


@router.get("/tenants/{tenant_id}/support/tickets")
def list_tenant_tickets(tenant_id: UUID, db: Session = Depends(get_db), current: User = Depends(get_current_user)):
    if not current.is_platform_owner: require_tenant_membership(tenant_id, db, current)
    return _desk.list_tenant_tickets(tenant_id, db, current)


@router.get("/tenants/{tenant_id}/support/tickets/{ticket_id}")
def get_ticket(tenant_id: UUID, ticket_id: UUID, db: Session = Depends(get_db), current: User = Depends(get_current_user)):
    if not current.is_platform_owner: require_tenant_membership(tenant_id, db, current)
    return _desk.get_ticket(tenant_id, ticket_id, db, current)


@router.post("/tenants/{tenant_id}/support/tickets/{ticket_id}/messages", status_code=201)
def add_ticket_message(tenant_id: UUID, ticket_id: UUID, payload: TicketMessageCreate, db: Session = Depends(get_db), current: User = Depends(get_current_user)):
    if not current.is_platform_owner: require_tenant_membership(tenant_id, db, current)
    return _desk.add_ticket_message(tenant_id, ticket_id, payload, db, current)


@router.get("/support/tickets")
def platform_support_queue(status: SupportTicketStatus | None = None, priority: SupportTicketPriority | None = None, db: Session = Depends(get_db), current: User = Depends(require_platform_owner)):
    return _desk.platform_support_queue(status, priority, db, current)


@router.patch("/support/tickets/{ticket_id}")
def update_support_ticket(ticket_id: UUID, payload: TicketUpdate, db: Session = Depends(get_db), current: User = Depends(require_platform_owner)):
    return _desk.update_support_ticket(ticket_id, payload, db, current)


@router.post("/service-incidents", status_code=201)
def create_incident(payload: IncidentCreate, db: Session = Depends(get_db), current: User = Depends(require_platform_owner)):
    return _desk.create_incident(payload, db, current)


@router.patch("/service-incidents/{incident_id}")
def update_incident(incident_id: UUID, payload: IncidentUpdate, db: Session = Depends(get_db), current: User = Depends(require_platform_owner)):
    return _desk.update_incident(incident_id, payload, db, current)


@router.get("/platform/business/summary")
def platform_business_summary(db: Session = Depends(get_db), current: User = Depends(require_platform_owner)):
    tenant_count = db.scalar(select(func.count(Tenant.id))) or 0
    user_count = db.scalar(select(func.count(User.id)).where(User.is_active.is_(True))) or 0
    mailbox_count = db.scalar(select(func.count(Mailbox.id))) or 0
    domain_count = db.scalar(select(func.count(Domain.id))) or 0
    active_subscriptions = db.scalar(select(func.count(TenantSubscription.id)).where(TenantSubscription.status.in_([SubscriptionStatus.active, SubscriptionStatus.trialing]))) or 0
    mrr_minor = db.scalar(select(func.coalesce(func.sum(BillingPlan.monthly_price_minor), 0)).select_from(TenantSubscription).join(BillingPlan, BillingPlan.id == TenantSubscription.plan_id).where(TenantSubscription.status == SubscriptionStatus.active)) or 0
    open_invoice_minor = db.scalar(select(func.coalesce(func.sum(BillingInvoice.total_minor), 0)).where(BillingInvoice.status == InvoiceStatus.open)) or 0
    open_tickets = db.scalar(select(func.count(SupportTicket.id)).where(SupportTicket.status.in_([SupportTicketStatus.open, SupportTicketStatus.in_progress, SupportTicketStatus.pending_customer]))) or 0
    urgent_tickets = db.scalar(select(func.count(SupportTicket.id)).where(SupportTicket.priority == SupportTicketPriority.urgent, SupportTicket.status.notin_([SupportTicketStatus.resolved, SupportTicketStatus.closed]))) or 0
    return {"currency": "LSL", "tenants": int(tenant_count), "active_users": int(user_count), "mailboxes": int(mailbox_count), "domains": int(domain_count), "active_or_trial_subscriptions": int(active_subscriptions), "mrr_minor": int(mrr_minor), "open_invoice_minor": int(open_invoice_minor), "open_support_tickets": int(open_tickets), "urgent_support_tickets": int(urgent_tickets)}


@router.post("/billing/invoices/{invoice_id}/mark-paid")
def mark_invoice_paid_manual(invoice_id: UUID, payload: ManualPayment, db: Session = Depends(get_db), current: User = Depends(require_platform_owner)):
    invoice = db.get(BillingInvoice, invoice_id)
    if invoice is None: raise HTTPException(status_code=404, detail="Invoice not found")
    invoice.status = InvoiceStatus.paid; invoice.paid_at = datetime.now(timezone.utc)
    if invoice.subscription_id:
        subscription = db.get(TenantSubscription, invoice.subscription_id)
        if subscription is not None:
            subscription.status = SubscriptionStatus.active; subscription.past_due_since = None; subscription.grace_ends_at = None
    db.add(AuditLog(tenant_id=invoice.tenant_id, actor_user_id=current.id, action="billing.invoice.manual_payment", resource_type="billing_invoice", resource_id=str(invoice.id), metadata_json='{"payment_reference":"manual"}'))
    db.commit(); return {"paid": True, "invoice_id": str(invoice.id), "reference": payload.reference}


@router.post("/tenants/{tenant_id}/billing/manual-invoice", status_code=201)
def customer_request_invoice(tenant_id: UUID, db: Session = Depends(get_db), current: User = Depends(get_current_user)):
    require_tenant_permission(tenant_id, "billing.manage", db, current)
    try: invoice = generate_invoice(db, tenant_id)
    except ValueError as exc: raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"invoice_id": str(invoice.id), "invoice_number": invoice.invoice_number, "currency": invoice.currency, "total_minor": invoice.total_minor, "status": invoice.status.value, "due_at": invoice.due_at.isoformat() if invoice.due_at else None, "payment_method": "manual", "payment_reference": invoice.invoice_number}
