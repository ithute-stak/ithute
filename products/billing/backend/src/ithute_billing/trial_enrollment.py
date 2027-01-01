"""Review and record one non-renewing free local trial in a dedicated Billing store.

No account licenses, external subscription, invoice, payment, communications,
resource provisioning or catalog mutations are issued by this workflow.
"""
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import Depends, HTTPException, Response
from sqlalchemy import (CheckConstraint, Column, JSON, MetaData, String, Table,
                        select)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PgUUID, insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from .models import BillingPlan, SubscriptionStatus, TenantSubscription
from .plan_drafts import _catalog, _terms
from .pricing import _limits, _overage_rates, calculate_overage
from .service import _utc
from .trial_policy import PROVIDER, receipt, review, subscription_id, verify_receipt


metadata = MetaData(schema="billing")
history = Table(
    "local_trial_history_v1", metadata,
    Column("tenant_id", PgUUID(as_uuid=True), primary_key=True),
    Column("operation", String(6), primary_key=True),
    Column("snapshot", JSON().with_variant(JSONB(), "postgresql"), nullable=False),
    CheckConstraint("operation IN ('start','cancel')", name="local_trial_operation"),
)


def provision(engine):
    """Explicit one-time setup; never called at startup or against host storage."""
    with engine.begin() as db:
        if db.dialect.name != "postgresql":
            raise ValueError("Dedicated PostgreSQL Billing store required")
        db.execute(select(TenantSubscription.id).limit(0))
        metadata.create_all(db, checkfirst=False)


def _error(status):
    return HTTPException(status, {
        403: "Trial enrollment permission required",
        404: "Trial receipt unavailable",
        409: "Review current trial details again",
        422: "Invalid trial enrollment request",
        503: "Trial enrollment storage or usage unavailable",
    }[status], headers={"Cache-Control": "private, no-store"})


def _get(db, tenant, operation):
    record = db.scalar(select(history.c.snapshot).where(
        history.c.tenant_id == tenant, history.c.operation == operation))
    if record is None:
        return None
    try:
        record = verify_receipt(record)
        if (record["tenant_id"], record["operation"]) != (str(tenant), operation):
            raise ValueError()
    except (KeyError, TypeError, ValueError, AttributeError):
        raise _error(409) from None
    return record


def _pair(db, tenant):
    start, cancel = _get(db, tenant, "start"), _get(db, tenant, "cancel")
    if cancel is not None and (start is None or
            cancel["prior"] != start["receipt_digest"] or any(
                cancel[key] != start[key] for key in (
                    "tenant_id", "subscription_id", "plan_id", "name", "code",
                    "days", "terms", "limits", "start", "end"))):
        raise _error(409)
    return start, cancel


def _append(db, tenant, recorded):
    dialect = db.get_bind().dialect.name
    if dialect not in ("postgresql", "sqlite"):
        raise ValueError("Unsupported trial store")
    statement = pg_insert(history) if dialect == "postgresql" else sqlite_insert(history)
    return db.execute(statement.values(
        tenant_id=tenant, operation=recorded["operation"], snapshot=recorded,
    ).on_conflict_do_nothing(index_elements=[history.c.tenant_id, history.c.operation])
        .returning(history.c.operation)).scalar_one_or_none() is not None


def _subscription(db, tenant, *, lock=False):
    query = select(TenantSubscription).where(TenantSubscription.tenant_id == tenant)
    return db.scalar(query.with_for_update() if lock else query)


def _owned(sub, start, *, canceled=False):
    """Never alter an existing, converted, transferred or externally amended trial."""
    if sub is None or start is None:
        return False
    return (
        str(sub.id) == start["subscription_id"] and
        str(sub.tenant_id) == start["tenant_id"] and
        str(sub.plan_id) == start["plan_id"] and sub.provider == PROVIDER and
        sub.provider_customer_id is None and sub.provider_subscription_id is None and
        sub.base_plan_id is None and sub.pending_plan_id is None and
        sub.pending_plan_effective_at is None and sub.past_due_since is None and
        sub.grace_ends_at is None and sub.cancel_at_period_end is False and
        sub.status == (SubscriptionStatus.canceled if canceled else SubscriptionStatus.trialing) and
        _utc(sub.current_period_start).isoformat(timespec="microseconds") == start["start"] and
        _utc(sub.current_period_end).isoformat(timespec="microseconds") == start["end"]
    )


def _free(plan):
    return (plan.monthly_price_minor == 0 and plan.annual_price_minor in (None, 0)
            and plan.setup_fee_minor == 0 and plan.minimum_term_months == 0
            and plan.allow_metered_overages is False and not plan.price_from
            and all(v == 0 for v in _overage_rates(plan).values())
            and all(v >= 0 for v in _limits(plan).values()))


def _plans(service, db, offers, tenant):
    approved = offers.for_tenant(tenant)
    return {ident: (plan, approved[plan.id]) for ident, plan in
            _catalog(service, db).items()
            if plan.id in approved and _free(plan)}


def _start_review(service, db, offers, usage, tenant, actor, plan_id):
    plans = _plans(service, db, offers, tenant)
    if plan_id not in plans:
        raise _error(409)
    plan, days = plans[plan_id]
    metrics = usage(db, tenant)
    if calculate_overage(plan, metrics)["items"]:
        raise _error(409)
    return review(tenant, actor, "start", plan.id, plan.name, plan.code,
                  days, _terms(plan), metrics, _limits(plan))


def _cancel_review(tenant, actor, start):
    return review(tenant, actor, "cancel", start["plan_id"], start["name"],
                  start["code"], start["days"], start["terms"], None, start["limits"],
                  prior=start["receipt_digest"])


def install(app, prefix, access, sessions, service, usage, offers):
    path = prefix + "/trial-enrollment"

    def manager(response: Response, grant=Depends(access.require("billing.manage"))):
        response.headers["Cache-Control"] = "private, no-store"
        try:
            tenant = UUID(grant.tenant)
        except (TypeError, ValueError, AttributeError):
            raise _error(403) from None
        if ("billing.read" not in grant.permissions or
                (access.licenses is not None and
                 not access.licenses.permits(grant.tenant, "billing.read"))):
            raise _error(403)
        return tenant, grant.subject

    @app.get(path)
    def index(ctx=Depends(manager)):
        tenant, actor = ctx
        try:
            with sessions() as db:
                start, cancel = _pair(db, tenant)
                sub = _subscription(db, tenant)
                plans = _plans(service, db, offers, tenant) if sub is None and start is None else {}
                return dict(tenant_id=str(tenant), actor=actor,
                            options=[dict(plan_id=ident, name=plan.name, code=plan.code,
                                          days=days) for ident, (plan, days) in plans.items()],
                            start=start, cancellation=cancel,
                            can_cancel=bool(start and cancel is None and _owned(sub, start)),
                            state=("canceled" if cancel and _owned(sub, start, canceled=True)
                                   else "started" if start and _owned(sub, start) else
                                   "unavailable" if sub is not None or start is not None
                                   else "eligible" if plans else "unavailable"))
        except SQLAlchemyError:
            raise _error(503) from None

    @app.get(path + "/preview")
    def preview(operation: str, plan_id: str | None = None, ctx=Depends(manager)):
        tenant, actor = ctx
        try:
            with sessions() as db:
                start, cancel = _pair(db, tenant)
                sub = _subscription(db, tenant)
                if operation == "start" and plan_id is not None:
                    if start is not None or sub is not None:
                        raise _error(409)
                    return _start_review(service, db, offers, usage, tenant, actor, plan_id)
                if operation == "cancel" and plan_id is None:
                    if cancel is not None or not _owned(sub, start):
                        raise _error(409)
                    return _cancel_review(tenant, actor, start)
                raise _error(422)
        except SQLAlchemyError:
            raise _error(503) from None

    @app.get(path + "/receipt")
    def read_receipt(operation: str, review_id: str, ctx=Depends(manager)):
        tenant, actor = ctx
        if operation not in ("start", "cancel"):
            raise _error(422)
        try:
            with sessions() as db:
                start, cancel = _pair(db, tenant)
                result = start if operation == "start" else cancel
                if result is None or result["actor"] != actor or result["review"] != review_id:
                    raise _error(404)
                return result
        except SQLAlchemyError:
            raise _error(503) from None

    @app.post(path)
    def save(payload: dict, ctx=Depends(manager)):
        tenant, actor = ctx
        operation = payload.get("operation")
        expected = {"operation", "review", "plan_id"} if operation == "start" else {"operation", "review"}
        if (operation not in ("start", "cancel") or set(payload) != expected or
                not isinstance(payload["review"], str) or len(payload["review"]) != 64):
            raise _error(422)
        if operation == "start" and not isinstance(payload["plan_id"], str):
            raise _error(422)
        try:
            with sessions() as db, db.begin():
                start, cancel = _pair(db, tenant)
                prior = start if operation == "start" else cancel
                if prior is not None:
                    return _replay(prior, actor, payload)
                if operation == "start":
                    if _subscription(db, tenant) is not None:
                        raced = _get(db, tenant, "start")
                        if raced is not None:
                            return _replay(raced, actor, payload)
                        raise _error(409)
                    checked = _start_review(service, db, offers, usage, tenant, actor,
                                            payload["plan_id"])
                    if checked["review"] != payload["review"]:
                        raise _error(409)
                    now = datetime.now(timezone.utc)
                    end = now + timedelta(days=checked["days"])
                    ident = subscription_id(checked)
                    result = receipt(checked, ident, now, end, now)
                    if not _append(db, tenant, result):
                        raced = _get(db, tenant, "start")
                        if raced is None:
                            raise _error(409)
                        return _replay(raced, actor, payload)
                    # No call to assign_subscription(): it overwrites an existing
                    # subscription and commits independently. The unique tenant
                    # constraint and a single transaction protect both records.
                    db.add(TenantSubscription(
                        id=ident, tenant_id=tenant, plan_id=UUID(checked["plan_id"]),
                        status=SubscriptionStatus.trialing, provider=PROVIDER,
                        current_period_start=now, current_period_end=end,
                        cancel_at_period_end=False,
                    ))
                    db.flush()
                    selected = db.get(BillingPlan, UUID(checked["plan_id"]), populate_existing=True)
                    if (selected is None or not _free(selected) or
                            not selected.is_active or not selected.customer_visible or
                            selected.lifecycle_state != "sellable" or selected.retired_at is not None or
                            _terms(selected) != checked["terms"]):
                        raise _error(409)
                    return result

                sub = _subscription(db, tenant, lock=True)
                start, cancel = _pair(db, tenant)
                if cancel is not None:
                    return _replay(cancel, actor, payload)
                if not _owned(sub, start):
                    raise _error(409)
                checked = _cancel_review(tenant, actor, start)
                if checked["review"] != payload["review"]:
                    raise _error(409)
                result = receipt(checked, sub.id, _utc(sub.current_period_start),
                                 _utc(sub.current_period_end), datetime.now(timezone.utc))
                if not _append(db, tenant, result):
                    raise _error(409)
                sub.status = SubscriptionStatus.canceled
                db.flush()
                return result
        except IntegrityError:
            raise _error(409) from None
        except SQLAlchemyError:
            raise _error(503) from None


def _replay(prior, actor, payload):
    if (prior["actor"] != actor or prior["review"] != payload["review"] or
            (prior["operation"] == "start" and prior["plan_id"] != payload["plan_id"])):
        raise _error(409)
    return prior


def permits_entitlement(db, subscription, plan):
    """Fail closed on a changed plan or an incomplete local evaluation history."""
    try:
        start, cancel = _pair(db, subscription.tenant_id)
        return (cancel is None and _owned(subscription, start) and _free(plan)
                and plan.is_active and plan.customer_visible
                and plan.lifecycle_state == "sellable" and plan.retired_at is None
                and _terms(plan) == start["terms"])
    except (HTTPException, SQLAlchemyError, ValueError, TypeError, AttributeError):
        return False
