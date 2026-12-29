from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select
import re, json
from typing import Callable


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")[:80]


@dataclass(frozen=True)
class Applications:
    models: object
    ensure_default_plans: Callable
    assign_subscription: Callable
    hash_password: Callable
    send_system_email: Callable
    frontend_url: Callable

    def _primary_applicant(self, db, tenant_id):
        membership = db.scalar(
            select(self.models.TenantMembership)
            .where(
                self.models.TenantMembership.tenant_id == tenant_id,
                self.models.TenantMembership.role
                == self.models.MembershipRole.tenant_admin,
            )
            .order_by(self.models.TenantMembership.created_at.asc())
        )
        return membership, db.get(
            self.models.User, membership.user_id
        ) if membership else None

    def _application_out(self, db, tenant):
        _membership, user = self._primary_applicant(db, tenant.id)
        if tenant.rejected_at is not None:
            state = "rejected"
        elif tenant.approved_at is not None and not tenant.requires_approval:
            state = "approved"
        else:
            state = "pending"
        return {
            "tenant_id": str(tenant.id),
            "company_name": tenant.name,
            "slug": tenant.slug,
            "status": state,
            "requested_plan_code": tenant.requested_plan_code,
            "applicant": {
                "user_id": str(user.id) if user else None,
                "full_name": user.full_name if user else None,
                "email": user.email if user else None,
                "email_verified": bool(user and user.email_verified_at),
            },
            "created_at": tenant.created_at.isoformat() if tenant.created_at else None,
            "approved_at": tenant.approved_at.isoformat()
            if tenant.approved_at
            else None,
            "rejected_at": tenant.rejected_at.isoformat()
            if tenant.rejected_at
            else None,
            "rejection_reason": tenant.rejection_reason,
        }

    def _create_application(self, payload, db):
        if not payload.terms_accepted:
            raise HTTPException(
                status_code=422,
                detail="Terms of Service and Acceptable Use Policy must be accepted",
            )

        email = str(payload.email).strip().lower()
        if db.scalar(select(self.models.User).where(self.models.User.email == email)):
            raise HTTPException(
                status_code=409, detail="An account already exists for this email"
            )

        self.ensure_default_plans(db)
        plan_code = payload.plan_code.strip().lower()
        plan = db.scalar(
            select(self.models.BillingPlan).where(
                self.models.BillingPlan.code == plan_code,
                self.models.BillingPlan.is_active.is_(True),
            )
        )
        if plan is None:
            raise HTTPException(status_code=404, detail="Selected plan is unavailable")

        slug = _slug(payload.company_name)
        if not slug:
            raise HTTPException(
                status_code=422, detail="Unable to create a company slug"
            )
        if db.scalar(select(self.models.Tenant).where(self.models.Tenant.slug == slug)):
            slug = f"{slug[:68]}-{uuid4().hex[:8]}"

        tenant = self.models.Tenant(
            name=payload.company_name.strip(),
            slug=slug,
            requested_plan_code=plan.code,
            requires_approval=True,
            approved_by_user_id=None,
            rejected_at=None,
            rejection_reason=None,
        )
        user = self.models.User(
            email=email,
            password_hash=self.hash_password(payload.password),
            full_name=payload.full_name.strip(),
            is_active=True,
        )
        db.add_all([tenant, user])
        db.flush()
        # Tenant defaults keep operator-created organizations active. Public signup is
        # the deliberate exception: clear approval after INSERT so the row is
        # unambiguously pending regardless of ORM/server default behavior.
        tenant.approved_at = None
        tenant.requires_approval = True
        db.flush()

        db.add(
            self.models.TenantMembership(
                tenant_id=tenant.id,
                user_id=user.id,
                role=self.models.MembershipRole.tenant_admin,
            )
        )
        db.add(
            self.models.CustomerProfile(
                tenant_id=tenant.id,
                billing_email=email,
                phone=payload.phone,
                country="Lesotho",
            )
        )
        db.add(
            self.models.Notification(
                tenant_id=tenant.id,
                user_id=user.id,
                category="onboarding",
                severity="info",
                title="Application received",
                message="Your company application is awaiting Ithute administrator approval. Your trial starts only after approval.",
                action_url="/dashboard",
            )
        )
        db.add(
            self.models.AuditLog(
                tenant_id=tenant.id,
                actor_user_id=user.id,
                action="customer.application.create",
                resource_type="tenant",
                resource_id=str(tenant.id),
            )
        )
        db.commit()
        db.refresh(tenant)

        return {
            "created": True,
            "approval_status": "pending",
            "tenant": {"id": str(tenant.id), "name": tenant.name, "slug": tenant.slug},
            "user": {
                "id": str(user.id),
                "email": user.email,
                "full_name": user.full_name,
            },
            "requested_plan": plan.code,
            "login_url": "/login",
        }

    def list_customer_applications(self, status_filter, db, current):
        query = select(self.models.Tenant).where(
            self.models.Tenant.requested_plan_code.is_not(None)
        )
        if status_filter == "pending":
            query = query.where(
                self.models.Tenant.requires_approval.is_(True),
                self.models.Tenant.rejected_at.is_(None),
            )
        elif status_filter == "approved":
            query = query.where(
                self.models.Tenant.requires_approval.is_(False),
                self.models.Tenant.approved_at.is_not(None),
                self.models.Tenant.rejected_at.is_(None),
            )
        elif status_filter == "rejected":
            query = query.where(self.models.Tenant.rejected_at.is_not(None))
        rows = db.scalars(
            query.order_by(self.models.Tenant.created_at.desc()).limit(500)
        ).all()
        return {"items": [self._application_out(db, row) for row in rows]}

    def approve_customer_application(self, tenant_id, db, current):
        tenant = db.scalar(
            select(self.models.Tenant)
            .where(self.models.Tenant.id == tenant_id)
            .with_for_update()
        )
        if tenant is None or tenant.requested_plan_code is None:
            raise HTTPException(
                status_code=404, detail="Customer application not found"
            )
        if tenant.rejected_at is not None:
            raise HTTPException(
                status_code=409, detail="Rejected applications cannot be approved"
            )

        existing_subscription = db.scalar(
            select(self.models.TenantSubscription).where(
                self.models.TenantSubscription.tenant_id == tenant.id
            )
        )
        if tenant.approved_at is not None and not tenant.requires_approval:
            if existing_subscription is None:
                raise HTTPException(
                    status_code=409,
                    detail="Approved customer has no subscription; manual repair required",
                )
            return self._application_out(db, tenant)

        self.ensure_default_plans(db)
        plan = db.scalar(
            select(self.models.BillingPlan).where(
                self.models.BillingPlan.code == tenant.requested_plan_code,
                self.models.BillingPlan.is_active.is_(True),
            )
        )
        if plan is None:
            raise HTTPException(
                status_code=409, detail="Requested plan is no longer available"
            )
        if existing_subscription is not None:
            raise HTTPException(
                status_code=409, detail="Pending application already has a subscription"
            )

        tenant.approved_at = datetime.now(timezone.utc)
        tenant.approved_by_user_id = current.id
        tenant.requires_approval = False
        subscription = self.assign_subscription(
            db, tenant.id, plan, self.models.SubscriptionStatus.trialing, period_days=14
        )
        _membership, applicant = self._primary_applicant(db, tenant.id)
        if applicant:
            db.add(
                self.models.Notification(
                    tenant_id=tenant.id,
                    user_id=applicant.id,
                    category="onboarding",
                    severity="success",
                    title="Your Ithute company has been approved",
                    message="Your 14-day trial is now active. You can start configuring your services.",
                    action_url="/dashboard",
                )
            )
        db.add(
            self.models.AuditLog(
                tenant_id=tenant.id,
                actor_user_id=current.id,
                action="customer.application.approve",
                resource_type="tenant",
                resource_id=str(tenant.id),
            )
        )
        db.commit()
        db.refresh(tenant)

        if applicant:
            try:
                self.send_system_email(
                    applicant.email,
                    "Your Ithute company account has been approved",
                    f"Hello {applicant.full_name},\n\n"
                    f"{tenant.name} has been approved on Ithute. Your 14-day trial starts now.\n\n"
                    f"Sign in at {self.frontend_url().rstrip('/')}/login to continue.\n",
                )
            except Exception:
                pass

        result = self._application_out(db, tenant)
        result["subscription"] = {
            "plan": plan.code,
            "status": subscription.status.value,
            "trial_ends_at": subscription.current_period_end.isoformat(),
        }
        return result

    def reject_customer_application(self, tenant_id, payload, db, current):
        tenant = db.scalar(
            select(self.models.Tenant)
            .where(self.models.Tenant.id == tenant_id)
            .with_for_update()
        )
        if tenant is None or tenant.requested_plan_code is None:
            raise HTTPException(
                status_code=404, detail="Customer application not found"
            )
        if tenant.approved_at is not None and not tenant.requires_approval:
            raise HTTPException(
                status_code=409,
                detail="An approved customer cannot be rejected from the application queue",
            )

        tenant.requires_approval = True
        tenant.approved_at = None
        tenant.approved_by_user_id = None
        tenant.rejected_at = datetime.now(timezone.utc)
        tenant.rejection_reason = payload.reason.strip()
        _membership, applicant = self._primary_applicant(db, tenant.id)
        if applicant:
            db.add(
                self.models.Notification(
                    tenant_id=tenant.id,
                    user_id=applicant.id,
                    category="onboarding",
                    severity="warning",
                    title="Ithute application update",
                    message=f"Your company application was not approved: {tenant.rejection_reason}",
                    action_url="/dashboard",
                )
            )
        db.add(
            self.models.AuditLog(
                tenant_id=tenant.id,
                actor_user_id=current.id,
                action="customer.application.reject",
                resource_type="tenant",
                resource_id=str(tenant.id),
                metadata_json=json.dumps(
                    {"reason": tenant.rejection_reason}, sort_keys=True
                ),
            )
        )
        db.commit()
        db.refresh(tenant)
        return self._application_out(db, tenant)

    def my_customer_application(self, db, current):
        membership = db.scalar(
            select(self.models.TenantMembership)
            .where(
                self.models.TenantMembership.user_id == current.id,
                self.models.TenantMembership.role
                == self.models.MembershipRole.tenant_admin,
            )
            .order_by(self.models.TenantMembership.created_at.asc())
        )
        if membership is None:
            return {"application": None}
        tenant = db.get(self.models.Tenant, membership.tenant_id)
        if tenant is None or tenant.requested_plan_code is None:
            return {"application": None}
        return {"application": self._application_out(db, tenant)}
