"""Reviewed local profile updates, preserving omitted fields and existing IDs.

Exact recovery reports only the original actor's unchanged *current* result.
Later profile writes invalidate the exact receipt; we do not reconstruct
historical private values or store them again in audit records.
"""
import re
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, EmailStr, Field, TypeAdapter, UUID4, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from . import storage as m
from .desk import _profile_out
from .profiles import ProfileUpdate
from .profile_review_identity import event_identity, request_digest, review_token

ACTION = "customer.profile.update.reviewed"


class ProfileChanges(ProfileUpdate):
    model_config = ConfigDict(extra="forbid")
    billing_email: str | None = Field(default=None, max_length=320, strict=True)

    @model_validator(mode="after")
    def actual_fields(self):
        if not self.model_fields_set:
            raise ValueError("At least one explicit profile change is required")
        if self.billing_email is not None and TypeAdapter(EmailStr).validate_python(self.billing_email) != self.billing_email:
            raise ValueError("Use the canonical billing email")
        return self


class ProfileReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID4
    review_token: str = Field(pattern=r"^[a-f0-9]{64}$")
    changes: ProfileChanges


def current(scope):
    db, tenant, actor = scope
    row = db.scalar(select(m.CustomerProfile).where(m.CustomerProfile.tenant_id == tenant))
    revision = db.scalar(select(func.count(m.AuditLog.id)).where(
        m.AuditLog.tenant_id == tenant,
        m.AuditLog.action.in_(("customer.profile.update", ACTION)),
    ))
    if row is None and revision:
        raise HTTPException(409, "Profile history requires independent review")
    values = _profile_out(row or m.CustomerProfile(tenant_id=tenant, country="Lesotho"))
    if values.pop("tenant_id") != str(tenant):
        raise HTTPException(409, "Profile scope requires independent review")
    return row, dict(tenant_id=str(tenant), actor_id=str(actor.id),
                     profile_id=str(row.id) if row else None,
                     revision=revision, profile=values)


def view(scope):
    _, state = current(scope)
    return dict(**state, review_token=review_token(state))


def event_for(scope, reference):
    db, tenant, _ = scope
    found = db.scalars(select(m.AuditLog).where(
        m.AuditLog.tenant_id == tenant, m.AuditLog.action == ACTION,
        m.AuditLog.resource_id.startswith(str(reference)+":"),
    ).limit(2)).all()
    if len(found) > 1:
        raise HTTPException(409, "Profile history requires independent review")
    return found[0] if found else None


def receipt(scope, reference, *, expected_digest=None, event=None):
    _, tenant, actor = scope
    event = event if event is not None else event_for(scope, reference)
    if event is None or event.actor_user_id != actor.id:
        raise HTTPException(404, "Unknown profile request reference")
    digest = event.resource_id.partition(":")[2]
    if (event.resource_type != "customer_profile" or
            not re.fullmatch(r"[a-f0-9]{64}", digest) or
            (expected_digest is not None and digest != expected_digest)):
        raise HTTPException(409, "Profile request conflicts with stored history")
    _, state = current(scope)
    if (state["profile_id"] is None or
            event.id != event_identity(tenant, actor.id, reference, digest, state)):
        raise HTTPException(409, "Profile changed after this request; review current values")
    return dict(**state, request_id=str(reference), audit_id=str(event.id),
                review_token=review_token(state))


def update(scope, payload):
    db, tenant, actor = scope
    changes = payload.changes.model_dump(mode="json", exclude_unset=True)
    digest = request_digest(payload.review_token, changes)
    event = event_for(scope, payload.request_id)
    if event is not None:
        if event.actor_user_id != actor.id:
            raise HTTPException(409, "Profile request reference conflicts")
        return receipt(scope, payload.request_id, expected_digest=digest, event=event)
    row, state = current(scope)
    if payload.review_token != review_token(state):
        raise HTTPException(409, "Profile changed; reload before reviewing")
    if any(state["profile"][key] == value for key, value in changes.items()):
        raise HTTPException(422, "Submit only changed fields")
    try:
        if row is None:
            row = m.CustomerProfile(tenant_id=tenant, country=state["profile"]["country"])
            db.add(row)
        for key, value in changes.items():
            setattr(row, key, value)
        db.flush()
        values = _profile_out(row)
        values.pop("tenant_id")
        result = dict(state, profile_id=str(row.id), revision=state["revision"]+1,
                      profile=values)
        event = m.AuditLog(
            id=event_identity(tenant, actor.id, payload.request_id, digest, result),
            tenant_id=tenant, actor_user_id=actor.id, action=ACTION,
            resource_type="customer_profile",
            resource_id=f"{payload.request_id}:{digest}",
        )
        db.add(event)
        db.flush()
        recovered = receipt(scope, payload.request_id, expected_digest=digest, event=event)
        db.commit()
        return recovered
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Profile update conflicts with stored history") from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Profile update unconfirmed; check the stored reference") from None
    except HTTPException:
        db.rollback()
        raise
