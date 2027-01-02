from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_platform_owner
from app.core.config import settings
from app.core.security import hash_password
from app.db.session import get_db
from app.models import (
    AuditLog,
    BillingPlan,
    CustomerProfile,
    MembershipRole,
    Notification,
    SubscriptionStatus,
    Tenant,
    TenantMembership,
    TenantSubscription,
    User,
)
from app.services.billing import assign_subscription, ensure_default_plans
from app.services.signup_security import enforce_signup_rate_limit, ensure_public_signup_open, send_system_email

from app import models
from app.services.customer_operations_product import Applications, _slug


def _applications():
    return Applications(
        models, ensure_default_plans, assign_subscription, hash_password, send_system_email,
        lambda: settings.frontend_url,
    )


router = APIRouter(tags=["customer-applications"])


class CustomerApplicationCreate(BaseModel):
    company_name: str = Field(min_length=2, max_length=150)
    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    plan_code: str = Field(default="business", min_length=2, max_length=50)
    phone: str | None = Field(default=None, max_length=60)
    terms_accepted: bool


class RejectApplication(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


def _primary_applicant(db: Session, tenant_id: UUID) -> tuple[TenantMembership | None, User | None]:
    return _applications()._primary_applicant(db, tenant_id)


def _application_out(db: Session, tenant: Tenant) -> dict:
    return _applications()._application_out(db, tenant)


def _create_application(payload: CustomerApplicationCreate, db: Session) -> dict:
    return _applications()._create_application(payload, db)


@router.post("/public/customer-applications", status_code=201)
def create_customer_application(
    payload: CustomerApplicationCreate,
    request: Request,
    db: Session = Depends(get_db),
):
    ensure_public_signup_open()
    enforce_signup_rate_limit(request)
    return _create_application(payload, db)


@router.post("/public/signup", status_code=201, include_in_schema=False)
def legacy_public_signup(payload: CustomerApplicationCreate, db: Session = Depends(get_db)):
    # Registered before the historical instant-trial route. The global middleware
    # already applies domain/readiness checks and rate limiting to /public/signup.
    return _create_application(payload, db)


@router.get("/platform/customer-applications")
def list_customer_applications(
    status_filter: str = Query(default="pending", alias="status", pattern="^(pending|approved|rejected|all)$"),
    db: Session = Depends(get_db),
    current: User = Depends(require_platform_owner),
):
    return _applications().list_customer_applications(status_filter, db, current)


@router.post("/platform/customer-applications/{tenant_id}/approve")
def approve_customer_application(
    tenant_id: UUID,
    db: Session = Depends(get_db),
    current: User = Depends(require_platform_owner),
):
    return _applications().approve_customer_application(tenant_id, db, current)


@router.post("/platform/customer-applications/{tenant_id}/reject")
def reject_customer_application(
    tenant_id: UUID,
    payload: RejectApplication,
    db: Session = Depends(get_db),
    current: User = Depends(require_platform_owner),
):
    return _applications().reject_customer_application(tenant_id, payload, db, current)


@router.get("/me/customer-application")
def my_customer_application(
    db: Session = Depends(get_db),
    current: User = Depends(get_current_user),
):
    return _applications().my_customer_application(db, current)
