"""Explicit v1 rehearsal. No native decision, active trial, customer notification or grant."""

from datetime import datetime, timezone
import json
from uuid import UUID

from sqlalchemy import select, or_, text

from ithute_customer_operations import storage as m
from ithute_shared.login.organisations import organisations
from . import approved_application_seed as review
from . import customer_profile_seed as profiles
from .billing_plan_seed import FIELDS
from .customer_history import (
    archived_approvals as archive,
    APPROVAL_IMPORT,
    check_decision_events,
    require_archive_shape,
    require_events,
    require_inactive,
)
from .source_contract import freeze_source, require_current_target
from .target_contract import require_history_store, require_owner_store


def prepare(db):
    """Opt in explicitly on an offline staging destination. Caller owns the transaction."""
    require_current_target(db)
    if not db.engine.hide_parameters:
        raise ValueError("Private offline destination required")
    require_owner_store(db, "customer_operations", m.Account.__table__, apply=True)
    archive.create(db, checkfirst=True)
    require_history_store(db, archive, apply=True)
    require_archive_shape(db)


def _encode(value):
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat(timespec="microseconds")
    raise ValueError("Unexpected plan field")


def _project(evidence):
    request = evidence.request
    terms = dict(zip(FIELDS, evidence.plan_row, strict=True))
    values = dict(
        tenant_id=request.tenant,
        profile=request.profile,
        membership=request.membership,
        applicant=request.applicant,
        reviewer=evidence.reviewer,
        company_name=request.company,
        created_at=request.created,
        approved_at=evidence.approved_at,
        submission=evidence.submission,
        decision=evidence.decision,
        event_at=evidence.event_at,
        subscription=evidence.subscription,
        subscription_created=evidence.subscription_created,
        period_start=evidence.start,
        period_end=evidence.end,
        period_days=evidence.period_days,
        cutoff=evidence.cutoff,
        plan_id=terms["id"],
        plan_code=request.plan,
        terms=json.dumps(
            terms,
            default=_encode,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ),
    )
    events = {}
    for key, actor, action, at in (
        (
            evidence.submission,
            request.applicant,
            "customer.application.create",
            request.created,
        ),
        (
            evidence.decision,
            evidence.reviewer,
            "customer.application.approve",
            evidence.event_at,
        ),
    ):
        events[key] = dict(
            id=key,
            tenant_id=request.tenant,
            actor_user_id=actor,
            action=action,
            resource_type="tenant",
            resource_id=str(request.tenant),
            created_at=at,
        )
    return values, events


def stage(db, source, evidence, *, apply=False, operator=None):
    """Check the complete source again on preview, insert and replay. Never commit."""
    require_current_target(db)
    if (
        type(evidence) is not review.ApprovalV1
        or type(apply) is not bool
        or not db.engine.hide_parameters
        or source.dialect.name != "postgresql"
        or not source.hide_parameters
    ):
        raise ValueError("Explicit private snapshots required")
    evidence.validate()
    a = evidence.request
    actors = (a.applicant, evidence.reviewer)
    if apply and (type(operator) is not UUID or not operator.int or operator in actors):
        raise ValueError("Independent staging operator required")
    with source.connect() as src, src.begin(), db.begin_nested():
        freeze_source(src)
        if src.scalar(text("SELECT current_database()")) == db.scalar(
            text("SELECT current_database()")
        ):
            raise ValueError("Distinct frozen source required")
        review._application(src, evidence)
        review._trial(src, evidence)
        # A second connection could observe a different profile version.
        profile = profiles._read_snapshot(src, {a.tenant: a.profile})
        return _stage(db, evidence, actors, apply, operator, profile)


def _stage(db, evidence, actors, apply, operator, profile):
    a = evidence.request
    tenant = a.tenant
    audit = m.AuditLog.__table__
    require_owner_store(db, "customer_operations", m.Account.__table__, apply=apply)
    require_history_store(
        db,
        m.CustomerProfile.__table__,
        m.Application.__table__,
        m.TrialRequest.__table__,
        audit,
        archive,
        apply=apply,
    )
    require_archive_shape(db)

    def read(query):
        return db.execute(query.with_for_update() if apply else query)

    if (
        read(
            select(organisations.c.name, organisations.c.active).where(
                organisations.c.tenant == str(tenant)
            )
        ).all()
        != [(a.company, False)]
        or read(select(m.Account.tenant_id).where(m.Account.tenant_id == tenant)).all()
        != [(tenant,)]
        or read(
            select(m.CustomerProfile.id).where(m.CustomerProfile.tenant_id == tenant)
        ).all()
        != [(a.profile,)]
        or read(
            select(m.Application.tenant_id).where(m.Application.tenant_id == tenant)
        ).first()
        or read(
            select(m.TrialRequest.tenant_id).where(m.TrialRequest.tenant_id == tenant)
        ).first()
    ):
        raise ValueError(
            "Inactive organisation and reviewed profile without a local decision required"
        )
    # The history locks above prevent profile changes during apply. Verify
    # the complete dependency without ever inserting or repairing it here.
    comparison = profiles.stage(db, profile, [(tenant, a.profile)], apply=False)
    if comparison["matching"] != 1 or profile.rows[0].updated_at > evidence.cutoff:
        raise ValueError("Reviewed profile at cutoff required")
    require_inactive(db, tenant, actors, apply=apply)
    require_events(
        read,
        "profile.seed.v1",
        "customer_profile",
        {tenant: a.profile},
        {tenant},
        participants=actors,
    )
    values, history = _project(evidence)

    def matches():
        related = or_(
            archive.c.tenant_id == tenant,
            archive.c.profile == a.profile,
            archive.c.membership == a.membership,
            archive.c.subscription == evidence.subscription,
            archive.c.submission.in_(history),
            archive.c.decision.in_(history),
        )
        rows = read(select(archive).where(related).limit(2)).mappings().all()
        if rows and [dict(r) for r in rows] != [values]:
            raise ValueError("Conflicting historical approval")
        check_decision_events(
            read,
            tenant,
            actors,
            history,
            bool(rows),
            APPROVAL_IMPORT,
            operator if apply else None,
        )
        return bool(rows)

    exists = matches()
    if apply and not exists:
        db.execute(archive.insert().values(**values))
        db.execute(audit.insert(), list(history.values()))
        db.execute(
            audit.insert().values(
                tenant_id=tenant,
                actor_user_id=operator,
                action=APPROVAL_IMPORT,
                resource_type="application",
                resource_id=str(tenant),
            )
        )
        if not matches():
            raise ValueError("Approval archive reconciliation failed")
    return dict(
        source=3, matched=3 if exists else 0, inserted=3 if apply and not exists else 0
    )
