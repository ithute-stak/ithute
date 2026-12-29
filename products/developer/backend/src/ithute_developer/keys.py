import json
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from sqlalchemy import select


def key_fields(key, raw=None):
    return dict(
        id=str(key.id),
        tenant_id=str(key.tenant_id),
        name=key.name,
        prefix=key.prefix,
        scopes=json.loads(key.scopes or "[]"),
        created_at=key.created_at.isoformat(),
        expires_at=key.expires_at.isoformat() if key.expires_at else None,
        revoked=key.revoked_at is not None,
        key=raw,
    )


def owned_keys(db, current, tenant_id, ApiKey):
    stmt = select(ApiKey).where(
        ApiKey.owner_user_id == current.id, ApiKey.tenant_id.is_not(None)
    )
    if tenant_id:
        stmt = stmt.where(ApiKey.tenant_id == tenant_id)
    rows = db.scalars(stmt.order_by(ApiKey.created_at.desc())).all()
    return rows


def issue_key(
    payload, db, current, ApiKey, AuditLog, generate_api_key, require_entitlement
):
    try:
        require_entitlement(db, payload.tenant_id, "api_key")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    raw, prefix, digest = generate_api_key()
    expires_at = (
        datetime.now(timezone.utc) + timedelta(days=payload.expires_in_days)
        if payload.expires_in_days
        else None
    )
    key = ApiKey(
        tenant_id=payload.tenant_id,
        owner_user_id=current.id,
        name=payload.name,
        prefix=prefix,
        key_hash=digest,
        scopes=json.dumps(sorted(set(payload.scopes))),
        expires_at=expires_at,
    )
    db.add(key)
    db.flush()
    db.add(
        AuditLog(
            tenant_id=payload.tenant_id,
            actor_user_id=current.id,
            action="api_key.create",
            resource_type="api_key",
            resource_id=str(key.id),
        )
    )
    db.commit()
    db.refresh(key)
    return key, raw


def revoke_key(key_id, db, current, ApiKey, AuditLog, tenant_id=None):
    key = db.get(ApiKey, key_id)
    if (
        not key
        or key.owner_user_id != current.id
        or (tenant_id is not None and key.tenant_id != tenant_id)
    ):
        raise HTTPException(status_code=404, detail="API key not found")
    if key.revoked_at is None:
        key.revoked_at = datetime.now(timezone.utc)
        db.add(
            AuditLog(
                tenant_id=key.tenant_id,
                actor_user_id=current.id,
                action="api_key.revoke",
                resource_type="api_key",
                resource_id=str(key.id),
            )
        )
        db.commit()


def live_key(raw_key, db, ApiKey, hash_token):
    key = db.scalar(select(ApiKey).where(ApiKey.key_hash == hash_token(raw_key)))
    now = datetime.now(timezone.utc)
    if (
        not key
        or key.revoked_at is not None
        or (
            key.expires_at is not None
            and (
                key.expires_at
                if key.expires_at.tzinfo
                else key.expires_at.replace(tzinfo=timezone.utc)
            )
            <= now
        )
    ):
        raise HTTPException(status_code=401, detail="Invalid or expired API key")
    return key
