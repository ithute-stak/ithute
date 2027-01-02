from __future__ import annotations
import hashlib
import json
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from . import models
from .catalog import DEFAULT_PLANS, LEGACY_PLAN_CODES
from .payments import apply_payment
from .pricing import _limits, _can_meter_resource, calculate_overage
from .trial_policy import PROVIDER


def _utc(value: datetime) -> datetime:
    # SQLite drops tzinfo when reading the UTC periods written by Billing.
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _trial_state(start, end, checked):
    if not isinstance(start, datetime) or not isinstance(end, datetime):
        return "invalid"
    start, end, checked = _utc(start), _utc(end), _utc(checked)
    if start >= end:
        return "invalid"
    if checked < start:
        return "scheduled"
    return "open" if checked < end else "expired"


class Billing:
    """The composition root supplies usage readings and, optionally, legacy mappings."""

    def __init__(self, usage, mappings=models):
        self.usage = usage
        self.models = mappings

    def public_plan_query(self):
        return (
            select(self.models.BillingPlan)
            .where(
                self.models.BillingPlan.is_active.is_(True),
                self.models.BillingPlan.customer_visible.is_(True),
                self.models.BillingPlan.lifecycle_state == "sellable",
                self.models.BillingPlan.code.not_in(LEGACY_PLAN_CODES),
                ~self.models.BillingPlan.code.like("effective-%"),
            )
            .order_by(
                self.models.BillingPlan.sort_order,
                self.models.BillingPlan.annual_price_minor,
                self.models.BillingPlan.monthly_price_minor,
                self.models.BillingPlan.name,
            )
        )

    def ensure_default_plans(self, db: Session) -> None:
        existing = set(db.scalars(select(self.models.BillingPlan.code)).all())
        changed = False
        for values in DEFAULT_PLANS:
            if values["code"] in existing:
                continue
            db.add(
                self.models.BillingPlan(
                    **values, lifecycle_state="legacy", customer_visible=False
                )
            )
            changed = True
        if changed:
            db.commit()

    def capture_usage(
        self,
        db: Session,
        tenant_id: UUID,
        period_start: datetime | None = None,
        period_end: datetime | None = None,
    ) -> models.UsageSnapshot:
        usage = self.usage(db, tenant_id)
        snapshot = self._snapshot(db, tenant_id, usage, period_start, period_end)
        db.commit()
        db.refresh(snapshot)
        return snapshot

    def _snapshot(self, db, tenant_id, usage, period_start, period_end):
        snapshot = self.models.UsageSnapshot(
            tenant_id=tenant_id,
            mailboxes=usage["mailboxes"],
            domains=usage["domains"],
            storage_bytes=usage["allocated_storage_bytes"],
            api_keys=usage["api_keys"],
            hosted_projects=usage["hosted_projects"],
            hosting_storage_bytes=usage["hosting_storage_bytes"],
            hosting_database_count=usage["hosting_database_count"],
            hosting_database_storage_bytes=usage["hosting_database_storage_bytes"],
            hosting_source_storage_bytes=usage["hosting_source_storage_bytes"],
            period_start=period_start,
            period_end=period_end,
        )
        db.add(snapshot)
        db.flush()
        return snapshot

    def get_subscription(
        self, db: Session, tenant_id: UUID
    ) -> models.TenantSubscription | None:
        return db.scalar(
            select(self.models.TenantSubscription).where(
                self.models.TenantSubscription.tenant_id == tenant_id
            )
        )

    def assign_subscription(
        self,
        db: Session,
        tenant_id: UUID,
        plan: models.BillingPlan,
        status: models.SubscriptionStatus,
        period_days: int = 30,
    ) -> models.TenantSubscription:
        now = datetime.now(timezone.utc)
        subscription = self.get_subscription(db, tenant_id)
        if subscription is not None and subscription.provider == PROVIDER:
            raise ValueError("A standalone trial cannot be overwritten or renewed")
        if subscription is None:
            subscription = self.models.TenantSubscription(
                tenant_id=tenant_id,
                plan_id=plan.id,
                status=status,
                current_period_start=now,
                current_period_end=now + timedelta(days=period_days),
                provider="manual",
            )
            db.add(subscription)
        else:
            subscription.plan_id = plan.id
            subscription.status = status
            subscription.current_period_start = now
            subscription.current_period_end = now + timedelta(days=period_days)
            subscription.cancel_at_period_end = False
        if status != self.models.SubscriptionStatus.past_due:
            subscription.past_due_since = None
            subscription.grace_ends_at = None
        db.commit()
        db.refresh(subscription)
        return subscription

    def trial_review(self, db: Session, tenant_id: UUID, *, now: datetime | None = None) -> dict:
        """Return only local period evidence, without consulting usage or issuing access."""
        model = self.models.TenantSubscription
        rows = db.execute(
            select(model.status, model.current_period_start, model.current_period_end)
            .where(model.tenant_id == tenant_id)
            .limit(2)
        ).all()
        if len(rows) > 1:
            raise ValueError("Conflicting subscription periods")
        checked = _utc(now or datetime.now(timezone.utc))
        result = dict(
            tenant_id=str(tenant_id), checked=checked.isoformat(timespec="microseconds"),
            state="not_trial" if rows else "missing", start=None, end=None,
        )
        if not rows or rows[0].status != self.models.SubscriptionStatus.trialing:
            return result
        _, start, end = rows[0]
        state = _trial_state(start, end, checked)
        if state == "invalid":
            raise ValueError("Invalid trial period")
        result.update(
            state=state, start=_utc(start).isoformat(timespec="microseconds"),
            end=_utc(end).isoformat(timespec="microseconds"),
        )
        return result

    def entitlement_decision(
        self,
        db: Session,
        tenant_id: UUID,
        resource: str,
        requested_storage_bytes: int = 0,
        now: datetime | None = None,
    ) -> dict:
        now = now or datetime.now(timezone.utc)
        usage = self.usage(db, tenant_id)
        subscription = self.get_subscription(db, tenant_id)
        if subscription is None:
            return {
                "allowed": False,
                "reason": "No active subscription",
                "usage": usage,
                "limits": None,
            }
        plan = db.get(self.models.BillingPlan, subscription.plan_id)
        if plan is None or not plan.is_active:
            return {
                "allowed": False,
                "reason": "Billing plan is unavailable",
                "usage": usage,
                "limits": None,
            }
        if subscription.status == self.models.SubscriptionStatus.canceled:
            return {
                "allowed": False,
                "reason": "Subscription is canceled",
                "usage": usage,
                "limits": _limits(plan),
            }
        if subscription.provider == PROVIDER:
            from .trial_enrollment import permits_entitlement

            if not permits_entitlement(db, subscription, plan):
                return {
                    "allowed": False,
                    "reason": "Standalone trial requires reconciliation",
                    "usage": usage,
                    "limits": _limits(plan),
                }
        if subscription.status == self.models.SubscriptionStatus.trialing:
            start, end = subscription.current_period_start, subscription.current_period_end
            if _trial_state(start, end, now) != "open":
                return {
                    "allowed": False,
                    "reason": "Trial is outside its subscription period",
                    "usage": usage,
                    "limits": _limits(plan),
                }
        if subscription.status == self.models.SubscriptionStatus.past_due and (
            subscription.grace_ends_at is None or _utc(subscription.grace_ends_at) <= _utc(now)
        ):
            return {
                "allowed": False,
                "reason": "Payment grace period has expired",
                "usage": usage,
                "limits": _limits(plan),
            }
        if subscription.status not in {
            self.models.SubscriptionStatus.trialing,
            self.models.SubscriptionStatus.active,
            self.models.SubscriptionStatus.past_due,
        }:
            return {
                "allowed": False,
                "reason": "Subscription does not allow new resources",
                "usage": usage,
                "limits": _limits(plan),
            }

        limits = _limits(plan)
        checks = {
            "domain": usage["domains"] + 1 <= limits["domains"],
            "mailbox": usage["mailboxes"] + 1 <= limits["mailboxes"]
            and usage["allocated_storage_bytes"] + requested_storage_bytes
            <= limits["storage_bytes"],
            "storage": usage["allocated_storage_bytes"] + requested_storage_bytes
            <= limits["storage_bytes"],
            "api_key": usage["api_keys"] + 1 <= limits["api_keys"],
            "hosting_project": limits["hosted_projects"] > 0
            and usage["hosted_projects"] + 1 <= limits["hosted_projects"]
            and usage["hosting_storage_bytes"] + requested_storage_bytes
            <= limits["hosting_storage_bytes"],
            "hosting_storage": usage["hosting_storage_bytes"] + requested_storage_bytes
            <= limits["hosting_storage_bytes"],
            "hosting_database": usage["hosting_database_count"] + 1
            <= limits["hosting_database_count"]
            and usage["hosting_database_storage_bytes"] + requested_storage_bytes
            <= limits["hosting_database_storage_bytes"],
            "hosting_database_storage": usage["hosting_database_storage_bytes"]
            + requested_storage_bytes
            <= limits["hosting_database_storage_bytes"],
            "hosting_source_storage": usage["hosting_source_storage_bytes"]
            + requested_storage_bytes
            <= limits["hosting_source_storage_bytes"],
        }
        if resource not in checks:
            raise ValueError(f"Unknown entitlement resource: {resource}")

        within_plan = checks[resource]
        metered = (
            False
            if within_plan
            else _can_meter_resource(
                plan, resource, usage, limits, requested_storage_bytes
            )
        )
        allowed = within_plan or metered
        reason = (
            "within plan"
            if within_plan
            else (
                "metered overage"
                if metered
                else f"{resource} entitlement limit reached"
            )
        )
        return {
            "allowed": allowed,
            "reason": reason,
            "usage": usage,
            "limits": limits,
            "subscription_status": subscription.status.value,
            "grace_ends_at": subscription.grace_ends_at.isoformat()
            if subscription.grace_ends_at
            else None,
            "metered_overage": metered,
            "overage": calculate_overage(plan, usage),
        }

    def generate_invoice(
        self, db: Session, tenant_id: UUID, due_days: int = 14
    ) -> models.BillingInvoice:
        subscription = db.scalar(
            select(self.models.TenantSubscription)
            .where(self.models.TenantSubscription.tenant_id == tenant_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if subscription is None:
            raise ValueError("Tenant has no subscription")
        if subscription.provider == PROVIDER:
            raise ValueError("A standalone trial cannot be invoiced")
        plan = db.get(self.models.BillingPlan, subscription.plan_id)
        if plan is None:
            raise ValueError("Subscription billing plan is unavailable")
        existing = db.scalar(
            select(self.models.BillingInvoice).where(
                self.models.BillingInvoice.tenant_id == tenant_id,
                self.models.BillingInvoice.period_start
                == subscription.current_period_start,
                self.models.BillingInvoice.period_end
                == subscription.current_period_end,
                self.models.BillingInvoice.status != self.models.InvoiceStatus.void,
            )
        )
        if existing is not None:
            return existing

        usage = self.usage(db, tenant_id)
        overage = calculate_overage(plan, usage)
        snapshot = self._snapshot(
            db,
            tenant_id,
            usage,
            subscription.current_period_start,
            subscription.current_period_end,
        )
        base_amount = int(plan.monthly_price_minor)
        overage_amount = int(overage["estimated_minor"])
        total = base_amount + overage_amount
        now = datetime.now(timezone.utc)
        invoice = self.models.BillingInvoice(
            tenant_id=tenant_id,
            subscription_id=subscription.id,
            usage_snapshot_id=snapshot.id,
            invoice_number=f"MDNS-{now:%Y%m%d}-{uuid4().hex[:10].upper()}",
            currency=plan.currency,
            base_amount_minor=base_amount,
            overage_amount_minor=overage_amount,
            usage_breakdown_json=json.dumps(overage, sort_keys=True),
            subtotal_minor=total,
            total_minor=total,
            status=self.models.InvoiceStatus.open,
            period_start=subscription.current_period_start,
            period_end=subscription.current_period_end,
            due_at=now + timedelta(days=due_days),
            finalized_at=now,
        )
        db.add(invoice)
        db.commit()
        db.refresh(invoice)
        return invoice

    def mark_past_due(
        self, db: Session, subscription: models.TenantSubscription, grace_days: int = 7
    ) -> models.TenantSubscription:
        if subscription.provider == PROVIDER:
            raise ValueError("A standalone trial cannot accrue payment debt")
        now = datetime.now(timezone.utc)
        subscription.status = self.models.SubscriptionStatus.past_due
        subscription.past_due_since = subscription.past_due_since or now
        subscription.grace_ends_at = now + timedelta(days=grace_days)
        db.commit()
        db.refresh(subscription)
        return subscription

    def mark_subscription_active(
        self, db: Session, subscription: models.TenantSubscription
    ) -> models.TenantSubscription:
        if subscription.provider == PROVIDER:
            raise ValueError("A standalone trial cannot be converted automatically")
        subscription.status = self.models.SubscriptionStatus.active
        subscription.past_due_since = None
        subscription.grace_ends_at = None
        db.commit()
        db.refresh(subscription)
        return subscription

    def process_payment_event(
        self,
        db: Session,
        provider: str,
        event_id: str,
        event_type: str,
        payload: dict,
        raw_body: bytes,
        signature_valid: bool,
        grace_days: int = 7,
    ) -> tuple[models.BillingPaymentEvent, bool]:
        if not signature_valid:
            raise ValueError("Invalid webhook signature")
        provider = provider.strip().lower()
        payload_hash = hashlib.sha256(raw_body).hexdigest()
        tenant_id = (
            UUID(str(payload["tenant_id"])) if payload.get("tenant_id") else None
        )
        invoice_id = (
            UUID(str(payload["invoice_id"])) if payload.get("invoice_id") else None
        )

        def replay(prior):
            if (
                prior.payload_hash != payload_hash
                or prior.event_type != event_type
                or prior.tenant_id != tenant_id
                or prior.invoice_id != invoice_id
            ):
                raise ValueError("Webhook event_id was reused with different content")
            return prior, True

        existing = db.scalar(
            select(self.models.BillingPaymentEvent).where(
                self.models.BillingPaymentEvent.provider == provider,
                self.models.BillingPaymentEvent.event_id == event_id,
            )
        )
        if existing is not None:
            return replay(existing)
        invoice = (
            db.get(
                self.models.BillingInvoice,
                invoice_id,
                with_for_update=True,
                populate_existing=True,
            )
            if invoice_id
            else None
        )
        if invoice_id and invoice is None:
            raise ValueError("Invoice not found")
        if invoice is not None:
            if tenant_id is not None and invoice.tenant_id != tenant_id:
                raise ValueError("Invoice does not belong to webhook tenant")
            # An invoice-only notification never grants subscription access.
        target_tenant = tenant_id if tenant_id is not None else (
            invoice.tenant_id if invoice is not None else None
        )
        if target_tenant is not None:
            target = self.get_subscription(db, target_tenant)
            if target is not None and target.provider == PROVIDER:
                raise ValueError("A standalone trial cannot receive payment events")
        event = self.models.BillingPaymentEvent(
            provider=provider,
            event_id=event_id,
            event_type=event_type,
            tenant_id=tenant_id,
            invoice_id=invoice_id,
            payload_hash=payload_hash,
            signature_valid=signature_valid,
            processed=False,
        )
        try:
            with db.begin_nested():
                db.add(event)
                db.flush()
        except IntegrityError:
            prior = db.scalar(
                select(self.models.BillingPaymentEvent).where(
                    self.models.BillingPaymentEvent.provider == provider,
                    self.models.BillingPaymentEvent.event_id == event_id,
                )
            )
            if prior is None:
                raise
            return replay(prior)
        try:
            subscription = self.get_subscription(db, tenant_id) if tenant_id else None
            with db.begin_nested():
                apply_payment(
                    event_type,
                    invoice,
                    subscription,
                    datetime.now(timezone.utc),
                    grace_days,
                    self.models.InvoiceStatus,
                    self.models.SubscriptionStatus,
                )
            event.processed = True
            event.processed_at = datetime.now(timezone.utc)
            event.error_message = None
            db.commit()
            db.refresh(event)
            return event, False
        except ValueError as exc:
            event.processed = False
            event.error_message = str(exc)[:500]
            db.commit()
            db.refresh(event)
            raise

    def billing_summary(self, db: Session, tenant_id: UUID) -> dict:
        usage = self.usage(db, tenant_id)
        subscription = self.get_subscription(db, tenant_id)
        if subscription is None:
            return {
                "subscription": None,
                "usage": usage,
                "entitlements": None,
                "within_plan": False,
                "overage": None,
            }
        entitlement_plan = db.get(self.models.BillingPlan, subscription.plan_id)
        if entitlement_plan is None:
            return {
                "subscription": {
                    "id": str(subscription.id),
                    "status": subscription.status.value,
                },
                "usage": usage,
                "entitlements": None,
                "within_plan": False,
                "overage": None,
            }
        base_plan = (
            db.get(
                self.models.BillingPlan,
                subscription.base_plan_id or subscription.plan_id,
            )
            or entitlement_plan
        )
        pending_plan = (
            db.get(self.models.BillingPlan, subscription.pending_plan_id)
            if subscription.pending_plan_id
            else None
        )
        limits = _limits(entitlement_plan)
        within = (
            usage["mailboxes"] <= limits["mailboxes"]
            and usage["domains"] <= limits["domains"]
            and usage["allocated_storage_bytes"] <= limits["storage_bytes"]
            and usage["api_keys"] <= limits["api_keys"]
            and usage["hosted_projects"] <= limits["hosted_projects"]
            and usage["hosting_storage_bytes"] <= limits["hosting_storage_bytes"]
            and usage["hosting_database_count"] <= limits["hosting_database_count"]
            and usage["hosting_database_storage_bytes"]
            <= limits["hosting_database_storage_bytes"]
            and usage["hosting_source_storage_bytes"]
            <= limits["hosting_source_storage_bytes"]
        )
        overage = calculate_overage(entitlement_plan, usage)
        return {
            "subscription": {
                "id": str(subscription.id),
                "status": subscription.status.value,
                "plan_code": base_plan.code,
                "plan_name": base_plan.name,
                "base_plan_code": base_plan.code,
                "base_plan_name": base_plan.name,
                "entitlement_plan_code": entitlement_plan.code,
                "entitlement_plan_name": entitlement_plan.name,
                "pending_plan_code": pending_plan.code if pending_plan else None,
                "pending_plan_name": pending_plan.name if pending_plan else None,
                "pending_plan_effective_at": subscription.pending_plan_effective_at.isoformat()
                if subscription.pending_plan_effective_at
                else None,
                "current_period_start": subscription.current_period_start.isoformat(),
                "current_period_end": subscription.current_period_end.isoformat(),
                "cancel_at_period_end": subscription.cancel_at_period_end,
                "past_due_since": subscription.past_due_since.isoformat()
                if subscription.past_due_since
                else None,
                "grace_ends_at": subscription.grace_ends_at.isoformat()
                if subscription.grace_ends_at
                else None,
            },
            "usage": usage,
            "entitlements": limits,
            "within_plan": within,
            "commercial_capacity_status": "within_plan"
            if within
            else ("metered_overage" if overage["fully_priced"] else "over_limit"),
            "overage": overage,
        }
