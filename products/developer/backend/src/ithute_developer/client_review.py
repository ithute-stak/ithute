"""Review a tenant client and its local webhook impact before disabling it."""

from hashlib import sha256
import json
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from . import storage as m
from .service import audit


class DisableClient(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: UUID
    id: UUID
    owner_user_id: UUID
    client_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]{1,159}$")
    requested_product: str
    review: str = Field(pattern=r"^[0-9a-f]{64}$")


def _snapshot(scope, client_id, *, lock=False):
    db, tenant, actor = scope

    def read(query):
        return db.scalars(query.with_for_update() if lock else query)

    row = read(
        select(m.Client).where(
            m.Client.tenant_id == tenant, m.Client.client_id == client_id
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(404, "Unknown client")
    if actor.id == row.owner_user_id:
        raise HTTPException(403, "Independent operator required")
    hooks = read(
        select(m.Subscription)
        .where(m.Subscription.tenant_id == tenant, m.Subscription.client == row.id)
        .order_by(m.Subscription.id)
    ).all()
    if any(
        (h.owner_user_id, h.product) != (row.owner_user_id, row.product) for h in hooks
    ):
        raise HTTPException(409, "Webhook ownership requires reconciliation")
    enabled = sum(h.active for h in hooks)
    if not row.active and enabled:
        raise HTTPException(409, "Inactive client still has active webhooks")
    public = dict(
        id=str(row.id),
        tenant_id=str(tenant),
        owner_user_id=str(row.owner_user_id),
        client_id=row.client_id,
        requested_product=row.product,
        name=row.name,
        scopes=row.scopes,
        active=row.active,
        webhooks=len(hooks),
        active_webhooks=enabled,
    )
    # The digest detects changed selections, including a replaced hook with
    # unchanged counts. The elevated session separately authorizes the write.
    binding = [
        public,
        str(actor.id),
        [[str(h.id), h.event, h.target, str(h.reference_id), h.active] for h in hooks],
    ]
    review = sha256(
        json.dumps(binding, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return row, hooks, dict(public, review=review)


def preview(scope, client_id):
    return _snapshot(scope, client_id)[2]


def disable_reviewed(scope, selection):
    # The tenant account lock is shared with registration, legacy disable
    # and webhook changes. A stale review must be read again, never reapplied.
    db, tenant, _ = scope
    if selection.tenant_id != tenant:
        raise HTTPException(409, "Organisation changed")
    row, hooks, current = _snapshot(scope, selection.client_id, lock=True)
    submitted = selection.model_dump(mode="json")
    if not row.active or any(current[k] != v for k, v in submitted.items()):
        raise HTTPException(409, "Review the current client and webhooks again")
    row.active = False
    for hook in hooks:
        if hook.active:
            hook.active = False
            audit(scope, hook, "webhook.disable")
    audit(scope, row, "client.disable")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Client change could not be reconciled") from None
    return dict(**submitted, active=False, disabled_webhooks=current["active_webhooks"])
