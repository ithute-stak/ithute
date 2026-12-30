"""Offline, insert-only application history with an explicitly reviewed rejection."""

from dataclasses import dataclass
from datetime import datetime
import json
from uuid import UUID

from sqlalchemy import func, or_, select, text

from ithute_customer_operations import storage as m
from ithute_shared.login.organisations import organisations
from ithute_shared.login.storage import accounts, sessions
from ithute_shared.security.storage import devices, factors, members, requests

from .application_seed import PendingV1
from .customer_history import require_events, require_inactive
from .customer_source import APPLICATION, require_source
from .source_contract import freeze_source, require_current_target, require_keys
from .target_contract import (
    require_history_store,
    require_owner_store,
    require_product_store,
)

CREATE = "customer.application.create"
REJECT = "customer.application.reject"
IMPORT = "seed.application.rejected.v1"


@dataclass(frozen=True, repr=False)
class RejectionV1:
    # Only the original identity fields are shared with pending applications.
    request: PendingV1
    submission: UUID
    decision: UUID
    reviewer: UUID
    event_at: datetime
    rejected_at: datetime
    reason: str
    cutoff: datetime

    def validate(self):
        a = self.request
        if type(a) is not PendingV1:
            raise ValueError("Expected the original application identity")
        a.check()
        keys = (
            a.tenant,
            a.applicant,
            a.membership,
            a.profile,
            self.submission,
            self.decision,
            self.reviewer,
        )
        if (
            any(type(key) is not UUID or not key.int for key in keys)
            or len(set(keys)) != len(keys)
            or not a.company.isprintable()
            or not a.plan.isprintable()
            or type(self.reason) is not str
            or not self.reason.isprintable()
            or not 3 <= len(self.reason) <= 500
            or self.reason != self.reason.strip()
            or any(
                type(t) is not datetime or t.utcoffset() is None
                for t in (a.created, self.event_at, self.rejected_at, self.cutoff)
            )
            or not a.created < self.event_at <= self.rejected_at <= self.cutoff
        ):
            raise ValueError("Invalid reviewed rejection")

    def history(self):
        a = self.request
        return {
            key: dict(
                id=key,
                tenant_id=a.tenant,
                actor_user_id=actor,
                action=action,
                resource_type="tenant",
                resource_id=str(a.tenant),
                created_at=at,
            )
            for key, actor, action, at in (
                (self.submission, a.applicant, CREATE, a.created),
                (self.decision, self.reviewer, REJECT, self.event_at),
            )
        }


def _verify_source(db, evidence):
    a = evidence.request
    require_source(db, APPLICATION)
    db.execute(
        text(
            "LOCK TABLE ONLY public.audit_logs, ONLY public.tenant_subscriptions IN ACCESS SHARE MODE"
        )
    )
    require_keys(
        db,
        ("audit_logs", "tenant_subscriptions"),
        set(),
        {("tenant_subscriptions", "tenant_id", "tenants")},
    )
    params = dict(
        tenant=a.tenant,
        reviewer=evidence.reviewer,
        event=evidence.event_at,
        resource=str(a.tenant),
        ids=list(evidence.history()),
        metadata=json.dumps({"reason": evidence.reason}, sort_keys=True),
    )
    # Do not select credentials, unrestricted audit payloads or contact details.
    rows = db.execute(
        text("""
        SELECT t.name,t.requested_plan_code,t.created_at,p.id,m.id,m.user_id,
               t.rejected_at,t.rejection_reason,
               (m.status='active' AND m.created_at=t.created_at AND u.created_at=t.created_at
                AND u.is_active AND NOT u.is_platform_owner) AS original_applicant
        FROM public.tenants t
        JOIN public.customer_profiles p ON p.tenant_id=t.id
        JOIN public.tenant_memberships m ON m.tenant_id=t.id AND m.role='tenant_admin'
        JOIN public.users u ON u.id=m.user_id
        WHERE t.id=:tenant AND t.status='active' AND t.requires_approval IS TRUE
          AND t.approved_at IS NULL AND t.approved_by_user_id IS NULL
          AND EXISTS (SELECT FROM public.users r WHERE r.id=:reviewer AND r.is_active
                      AND r.is_platform_owner AND r.created_at<=:event)
          AND NOT EXISTS (SELECT FROM public.tenant_memberships WHERE tenant_id=t.id AND user_id=:reviewer)
          AND NOT EXISTS (SELECT FROM public.tenant_subscriptions WHERE tenant_id=t.id OR tenant_id IS NULL)
        LIMIT 2
    """),
        params,
    ).all()
    if rows != [
        (
            a.company,
            a.plan,
            a.created,
            a.profile,
            a.membership,
            a.applicant,
            evidence.rejected_at,
            evidence.reason,
            True,
        )
    ]:
        raise ValueError("Missing or conflicting rejection ownership")
    records = (
        db.execute(
            text("""
        SELECT id,tenant_id,actor_user_id,action,resource_type,resource_id,created_at,
               CASE WHEN action='customer.application.reject' THEN metadata_json=:metadata
                    ELSE metadata_json IS NULL END AS matches
        FROM public.audit_logs WHERE id=ANY(CAST(:ids AS uuid[]))
           OR ((tenant_id=:tenant OR lower(resource_id)=:resource)
               AND action LIKE 'customer.application.%')
        LIMIT 3
    """),
            params,
        )
        .mappings()
        .all()
    )
    expected = evidence.history()
    for row in records:
        fields = dict(row)
        if fields.pop("matches") is not True or fields != expected.pop(row.id, None):
            raise ValueError("Ambiguous application audit trail")
    if expected:
        raise ValueError("Incomplete application audit trail")


def _require_placeholders(db, tenant, participants, apply):
    # A disabled account can still own a role or an unresolved request.
    security = (devices, factors, members, requests)
    present = db.scalar(text("""
        SELECT count(*) FROM pg_catalog.pg_class
        WHERE relnamespace='product_login'::regnamespace
          AND relname IN ('security_devices','security_factors','security_members','security_requests','security_events')
    """))
    if present not in (0, 5):
        raise ValueError("Incomplete security schema")
    require_product_store(
        db, "customer_operations", sessions, *(security if present else ()), apply=apply
    )
    subjects = [str(p) for p in participants]
    scope = (accounts.c.tenant == str(tenant)) & accounts.c.subject.in_(subjects)
    keys = select(accounts.c.id).where(scope)
    if db.scalar(
        select(
            keys.where(
                or_(
                    accounts.c.issuer.is_not(None),
                    accounts.c.external_id.is_not(None),
                    accounts.c.salt.is_not(None),
                    accounts.c.digest.is_not(None),
                )
            ).exists()
        )
    ):
        raise ValueError("Unlinked local placeholders required")
    for table in ((sessions, devices, factors, members) if present else (sessions,)):
        if db.scalar(
            select(select(table.c.account).where(table.c.account.in_(keys)).exists())
        ):
            raise ValueError("Existing session, device, factor or role requires review")
    if present and db.scalar(
        select(
            select(requests.c.id)
            .where(
                requests.c.tenant == str(tenant),
                or_(
                    requests.c.target.in_(subjects), requests.c.requester.in_(subjects)
                ),
            )
            .exists()
        )
    ):
        raise ValueError("Historical role request requires review")


def _stage(db, evidence, operator, apply):
    a = evidence.request
    tenant = a.tenant
    participants = (a.applicant, evidence.reviewer)
    require_owner_store(db, "customer_operations", m.Account.__table__, apply=apply)
    table, audit = m.Application.__table__, m.AuditLog.__table__
    require_history_store(
        db,
        m.CustomerProfile.__table__,
        table,
        m.TrialRequest.__table__,
        audit,
        apply=apply,
    )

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
            select(m.TrialRequest.tenant_id).where(m.TrialRequest.tenant_id == tenant)
        ).first()
    ):
        raise ValueError(
            "Inactive organisation, account and reviewed profile without a trial required"
        )
    require_inactive(read, tenant, participants)
    _require_placeholders(db, tenant, participants, apply)
    require_events(
        read,
        "profile.seed.v1",
        "customer_profile",
        {tenant: a.profile},
        {tenant},
        participants=participants,
    )
    values = dict(
        tenant_id=tenant,
        applicant=a.applicant,
        company_name=a.company,
        plan_code=a.plan,
        status="rejected",
        reviewer=evidence.reviewer,
        reason=evidence.reason,
        created_at=a.created,
        decided_at=evidence.rejected_at,
    )
    history = evidence.history()

    def matching():
        row = (
            read(select(table).where(table.c.tenant_id == tenant))
            .mappings()
            .one_or_none()
        )
        if row is not None and dict(row) != values:
            raise ValueError("Conflicting application")
        expected = dict(history) if row is not None else {}
        imported = False
        related = or_(
            audit.c.tenant_id == tenant, func.lower(audit.c.resource_id) == str(tenant)
        )
        actions = or_(
            audit.c.action.startswith("customer.application."),
            audit.c.action.startswith("seed.application."),
        )
        for event in read(
            select(audit)
            .where(or_(audit.c.id.in_(history), related & actions))
            .order_by(audit.c.id)
            .limit(4)
        ).mappings():
            if event.action == IMPORT:
                if (
                    imported
                    or row is None
                    or event.id in history
                    or event.tenant_id != tenant
                    or event.resource_type != "application"
                    or event.resource_id != str(tenant)
                    or event.actor_user_id in participants
                    or not event.actor_user_id.int
                    or (apply and event.actor_user_id != operator)
                ):
                    raise ValueError("Invalid rejection import record")
                imported = True
            elif dict(event) != expected.pop(event.id, None):
                raise ValueError("Unexpected decision history")
        if expected or imported != (row is not None):
            raise ValueError("Partial application history")
        return imported

    exists = matching()
    if apply and not exists:
        db.execute(table.insert().values(**values))
        db.execute(audit.insert(), list(history.values()))
        db.execute(
            audit.insert().values(
                tenant_id=tenant,
                actor_user_id=operator,
                action=IMPORT,
                resource_type="application",
                resource_id=str(tenant),
            )
        )
        if not matching():
            raise ValueError("Rejection reconciliation failed")
    return dict(
        source=3, matched=3 if exists else 0, inserted=3 if apply and not exists else 0
    )


def stage(db, source, evidence, *, apply=False, operator=None):
    """Preserve the application and both events. Count source rows separately from the import audit."""
    require_current_target(db)
    if (
        type(evidence) is not RejectionV1
        or type(apply) is not bool
        or not db.engine.hide_parameters
        or not source.hide_parameters
        or source.dialect.name != "postgresql"
    ):
        raise ValueError("Explicit private snapshots required")
    evidence.validate()
    if apply and (
        type(operator) is not UUID
        or not operator.int
        or operator in (evidence.request.applicant, evidence.reviewer)
    ):
        raise ValueError("Independent staging operator required")
    with source.connect() as src, src.begin(), db.begin_nested():
        freeze_source(src)
        if src.scalar(text("SELECT current_database()")) == db.scalar(
            text("SELECT current_database()")
        ):
            raise ValueError("Distinct frozen source required")
        _verify_source(src, evidence)
        return _stage(db, evidence, operator, apply)
