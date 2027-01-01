from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID
from typing import Callable
import hashlib, json, secrets
from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from . import storage as m
from .keys import live_key


@dataclass(frozen=True)
class Entitlement:
    tenant: UUID
    subject: UUID
    product: str
    active: bool
    verified_email: bool
    scopes: frozenset[str]
    key_limit: int


@dataclass(frozen=True)
class Reference:
    tenant: UUID
    subject: UUID
    product: str
    id: UUID


@dataclass(frozen=True)
class Developer:
    sessions: sessionmaker
    policy: Callable[[UUID, UUID, str], Entitlement | None]
    reference: Callable[[UUID, UUID, str, UUID], Reference | None]

    def grant(self, tenant, subject, product):
        try:
            grant = self.policy(tenant, subject, product)
        except OSError:
            raise HTTPException(503, "Entitlement check unavailable") from None
        if (
            not grant
            or (grant.tenant, grant.subject, grant.product)
            != (tenant, subject, product)
            or grant.active is not True
            or grant.verified_email is not True
        ):
            raise HTTPException(403, "Active verified account required")
        return grant

    def authorize(self, db, tenant, subject, product, scopes):
        grant = self.grant(tenant, subject, product)
        if not scopes or not set(scopes) <= grant.scopes:
            raise HTTPException(403, "Scope not granted")
        approval = db.scalar(
            select(m.Request.id).where(
                m.Request.tenant_id == tenant,
                m.Request.owner_user_id == subject,
                m.Request.product == product,
                m.Request.status == "approved",
            )
        )
        if not approval:
            raise HTTPException(403, "Product approval required")
        return grant

    def authenticate(self, raw, tenant, product, scope):
        """Resolve a single required product scope against current identity and Billing."""
        with self.sessions() as db:
            row = live_key(raw, db, m.ApiKey, digest)
            if (row.tenant_id, row.product) != (
                tenant,
                product,
            ) or scope not in json.loads(row.scopes):
                raise HTTPException(403, "Scope not granted")
            self.authorize(db, tenant, row.owner_user_id, product, [scope])
            return row.owner_user_id


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def generate():
    raw = "mdns_" + secrets.token_urlsafe(32)
    return raw, raw[:12], digest(raw)


def audit(scope, row, action):
    db, tenant, actor = scope
    db.add(
        m.AuditLog(
            tenant_id=tenant,
            actor_user_id=actor.id,
            action=action,
            resource_type=row.__tablename__,
            resource_id=str(row.id),
        )
    )


def save(scope, row, action):
    db = scope[0]
    try:
        db.add(row)
        db.flush()
        audit(scope, row, action)
        key = row.id
        db.commit()
        return key
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Duplicate or invalid resource") from exc


def owned(scope, model):
    _, tenant, actor = scope
    return select(model).where(
        model.tenant_id == tenant, model.owner_user_id == actor.id
    )


def prepare_request(service, scope, payload):
    db, tenant, actor = scope
    service.grant(tenant, actor.id, payload.product)
    requests = owned(scope, m.Request)
    recent = db.scalars(
        requests.where(
            m.Request.created_at >= datetime.now(timezone.utc) - timedelta(hours=24)
        ).limit(5)
    ).all()
    if len(recent) >= 5:
        raise HTTPException(429, "Daily request limit reached")
    if db.scalar(
        requests.where(
            m.Request.product == payload.product,
            m.Request.status.in_(["pending", "approved"]),
        )
    ):
        raise HTTPException(409, "Existing access request")
    return m.Request(
        tenant_id=tenant,
        owner_user_id=actor.id,
        product=payload.product,
        justification=payload.justification,
    )


def submit(service, scope, payload):
    row = prepare_request(service, scope, payload)
    return dict(id=save(scope, row, "access.request"), status="pending")


def decide(service, scope, key, decision, *, expected=None):
    db, tenant, actor = scope
    row = db.scalar(
        select(m.Request).where(m.Request.tenant_id == tenant, m.Request.id == key)
    )
    if not row:
        raise HTTPException(404, "Unknown request")
    if row.owner_user_id == actor.id:
        raise HTTPException(403, "Independent reviewer required")
    if expected is not None and expected != (row.owner_user_id, row.product):
        raise HTTPException(409, "Review details changed")
    if row.status != "pending":
        raise HTTPException(409, "Already decided")
    if decision == "approved":
        service.grant(tenant, row.owner_user_id, row.product)
    row.status = decision
    row.reviewer = actor.id
    row.decided_at = datetime.now(timezone.utc)
    audit(scope, row, "access." + decision)
    db.commit()
    return {"status": decision}


def enforce_limit(db, tenant, limit):
    count = db.scalar(
        select(func.count())
        .select_from(m.ApiKey)
        .where(
            m.ApiKey.tenant_id == tenant,
            m.ApiKey.revoked_at.is_(None),
            (m.ApiKey.expires_at.is_(None))
            | (m.ApiKey.expires_at > datetime.now(timezone.utc)),
        )
    )
    if count >= limit:
        raise ValueError("Tenant key limit reached")
