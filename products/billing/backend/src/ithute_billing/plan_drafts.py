"""Tenant-local planning only. Never modify a plan, subscription or invoice."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from uuid import UUID

from fastapi import Depends, HTTPException, Response
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import UUID as PgUUID, insert
from sqlalchemy.exc import SQLAlchemyError

from .catalog import LEGACY_PLAN_CODES
from .models import BillingPlan
from .pricing import calculate_overage, _limits

# Separate from the legacy schema and explicit even on a fresh installation.
history = Table(
    "plan_draft_history_v1",
    MetaData(schema="billing"),
    Column("tenant_id", PgUUID, primary_key=True),
    Column("revision", Integer, primary_key=True),
    Column("actor", String, nullable=False),
    Column("plan_id", PgUUID),
    Column("terms", String(64)),
    Column("review", String(64), nullable=False),
    Column(
        "saved_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
)


def provision(engine):
    """Explicit one-time addition to an initialized standalone Billing store."""
    with engine.begin() as db:
        if db.dialect.name != "postgresql":
            raise ValueError("Dedicated PostgreSQL Billing store required")
        db.execute(select(BillingPlan.id).limit(0))
        history.create(db, checkfirst=False)


def _error(status=409):
    return HTTPException(
        status,
        "Review plan drafts again" if status == 409 else "Plan draft unavailable",
        headers={"Cache-Control": "private, no-store"},
    )


def _digest(*values):
    material = json.dumps(
        values, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return sha256(material.encode("ascii")).hexdigest()


def _terms(plan):
    fields = {}
    for column in BillingPlan.__table__.columns:
        value = getattr(plan, column.key)
        if isinstance(value, datetime):
            value = value.astimezone(timezone.utc).isoformat()
        if isinstance(value, UUID):
            value = str(value)
        fields[column.key] = value
    return _digest("billing.plan.v1", fields)


def _review(grant, previous, terms, metrics):
    return _digest(
        "billing.plan-draft.v1",
        grant.tenant,
        grant.subject,
        previous.revision if previous else 0,
        previous.review if previous else None,
        terms,
        metrics,
    )


def _latest(db, tenant):
    return db.execute(
        select(history)
        .where(history.c.tenant_id == tenant)
        .order_by(history.c.revision.desc())
        .limit(1)
    ).first()


def _catalog(service, db, *, lock=False):
    query = service.public_plan_query().where(BillingPlan.retired_at.is_(None))
    if lock:
        query = query.with_for_update(read=True)
    plans = {}
    seen = set()
    for plan in db.scalars(query):
        code = plan.code.strip().casefold()
        if code.startswith("effective-") or code in LEGACY_PLAN_CODES:
            continue
        if (
            not code
            or code in seen
            or plan.code.strip() != plan.code
            or not plan.code.isprintable()
            or not plan.name.strip()
            or not plan.name.isprintable()
            or plan.minimum_term_months < 0
            or any(v < 0 for v in _limits(plan).values())
        ):
            raise _error(503)
        seen.add(code)
        plans[str(plan.id)] = plan
    return plans


def _option(plan, metrics, grant, previous):
    estimate = calculate_overage(plan, metrics)
    if any(v < 0 for v in estimate["rates"].values()):
        raise _error(503)
    coverage = "included"
    if estimate["items"]:
        coverage = "metered" if estimate["fully_priced"] else "over_limit"
    return dict(
        plan_id=str(plan.id),
        code=plan.code,
        name=plan.name,
        coverage=coverage,
        minimum_months=plan.minimum_term_months,
        mailboxes=plan.included_mailboxes,
        domains=plan.included_domains,
        review=_review(grant, previous, _terms(plan), metrics),
    )


def _receipt(tenant, revision, plan_id, review):
    return dict(
        product="billing",
        tenant_id=str(tenant),
        revision=revision,
        plan_id=plan_id,
        review=review,
    )


def install(app, prefix, access, sessions, service, usage):
    path = prefix + "/plan-draft"

    def manager(response: Response, grant=Depends(access.require("billing.manage"))):
        response.headers["Cache-Control"] = "private, no-store"
        try:
            tenant = UUID(grant.tenant)
        except ValueError:
            raise _error(403) from None
        if (
            str(tenant) != grant.tenant
            or "billing.read" not in grant.permissions
            or (
                access.licenses is not None
                and not access.licenses.permits(grant.tenant, "billing.read")
            )
        ):
            raise _error(403)
        return tenant, grant

    @app.get(path)
    def inspect(ctx=Depends(manager)):
        tenant, grant = ctx
        try:
            with sessions() as db:
                prior = _latest(db, tenant)
                plans = _catalog(service, db)
                saved = None
                withdraw = None
                if prior and prior.plan_id is not None:
                    plan = plans.get(str(prior.plan_id))
                    withdraw = _review(grant, prior, None, None)
                    if plan is None or prior.terms != _terms(plan):
                        saved = {"state": "outdated"}
                    else:
                        saved = dict(state="saved", name=plan.name, code=plan.code)
                try:
                    metrics = usage(db, tenant)
                except HTTPException as exc:
                    if exc.status_code != 503:
                        raise
                    metrics = None
                return dict(
                    product="billing",
                    tenant_id=str(tenant),
                    revision=prior.revision if prior else 0,
                    saved=saved,
                    withdraw=withdraw,
                    meter_available=metrics is not None,
                    items=(
                        []
                        if metrics is None
                        else [
                            _option(plan, metrics, grant, prior)
                            for plan in plans.values()
                            if not (
                                prior
                                and prior.plan_id == plan.id
                                and prior.terms == _terms(plan)
                            )
                        ]
                    ),
                )
        except SQLAlchemyError:
            raise _error(503) from None

    @app.post(path)
    def save(payload: dict, ctx=Depends(manager)):
        tenant, grant = ctx
        revision = payload.get("revision")
        review = payload.get("review")
        ident = payload.get("plan_id")
        if (
            set(payload) != {"revision", "plan_id", "review"}
            or type(revision) is not int
            or not 0 <= revision < 2147483647
            or type(review) is not str
            or not re.fullmatch("[0-9a-f]{64}", review)
            or (ident is not None and (type(ident) is not str or len(ident) != 36))
        ):
            raise _error(422)
        try:
            with sessions() as db, db.begin():
                prior = _latest(db, tenant)
                if (prior.revision if prior else 0) != revision:
                    if (
                        prior
                        and prior.revision == revision + 1
                        and prior.actor == grant.subject
                        and prior.review == review
                        and (str(prior.plan_id) if prior.plan_id else None) == ident
                    ):
                        return _receipt(tenant, prior.revision, ident, review)
                    raise _error()
                if ident is None:
                    if (
                        not prior
                        or not prior.plan_id
                        or _review(grant, prior, None, None) != review
                    ):
                        raise _error()
                    plan = terms = None
                else:
                    metrics = usage(db, tenant)
                    plan = _catalog(service, db, lock=True).get(ident)
                    if (
                        not plan
                        or _option(plan, metrics, grant, prior)["review"] != review
                    ):
                        raise _error()
                    terms = _terms(plan)
                    if prior and prior.plan_id == plan.id and prior.terms == terms:
                        raise _error()
                # Competing saves from one review cannot append two revisions.
                wrote = db.execute(
                    insert(history)
                    .values(
                        tenant_id=tenant,
                        revision=revision + 1,
                        actor=grant.subject,
                        plan_id=plan.id if plan else None,
                        terms=terms,
                        review=review,
                    )
                    .on_conflict_do_nothing(
                        index_elements=[history.c.tenant_id, history.c.revision]
                    )
                    .returning(history.c.revision)
                ).scalar_one_or_none()
                if wrote is None:
                    raise _error()
                return _receipt(tenant, wrote, ident, review)
        except SQLAlchemyError:
            raise _error(503) from None
