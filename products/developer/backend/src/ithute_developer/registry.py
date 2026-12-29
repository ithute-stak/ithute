from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError


def registry_list_secret_references(db, IthuteSecretReference):
    return [
        {
            "id": str(item.id),
            "product_id": item.product_id,
            "name": item.name,
            "provider": item.provider,
            "reference": item.reference,
            "version": item.version,
            "rotation_due_at": item.rotation_due_at.isoformat()
            if item.rotation_due_at
            else None,
            "last_rotated_at": item.last_rotated_at.isoformat()
            if item.last_rotated_at
            else None,
        }
        for item in db.scalars(
            select(IthuteSecretReference).order_by(IthuteSecretReference.name)
        )
    ]


def registry_create_secret_reference(
    db, payload, IthuteSecretReference, _product_or_404
):
    if payload.product_id:
        _product_or_404(db, payload.product_id)
    item = IthuteSecretReference(
        product_id=payload.product_id,
        name=payload.name,
        provider=payload.provider,
        reference=payload.reference,
        version=payload.version,
        rotation_due_at=payload.rotation_due_at,
        metadata_json=payload.metadata,
    )
    db.add(item)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="Secret reference already exists"
        ) from exc
    return {"id": str(item.id), "created": True}


def registry_developer_clients(db, IthuteDeveloperClient):
    return [
        {
            "id": str(item.id),
            "client_id": item.client_id,
            "name": item.name,
            "owner_ref": item.owner_ref,
            "allowed_products": item.allowed_products_json,
            "scopes": item.scopes_json,
            "is_active": item.is_active,
        }
        for item in db.scalars(
            select(IthuteDeveloperClient).order_by(IthuteDeveloperClient.name)
        )
    ]


def registry_create_developer_client(db, payload, IthuteDeveloperClient):
    item = IthuteDeveloperClient(
        client_id=payload.client_id,
        name=payload.name,
        owner_ref=payload.owner_ref,
        allowed_products_json=payload.allowed_products,
        scopes_json=payload.scopes,
    )
    db.add(item)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="Developer client already exists"
        ) from exc
    return {"id": str(item.id), "client_id": item.client_id}


def registry_create_webhook(
    db, payload, IthuteDeveloperClient, IthuteWebhookSubscription, _product_or_404
):
    if db.get(IthuteDeveloperClient, payload.developer_client_id) is None:
        raise HTTPException(status_code=404, detail="Developer client not found")
    if payload.product_id:
        _product_or_404(db, payload.product_id)
    item = IthuteWebhookSubscription(
        developer_client_id=payload.developer_client_id,
        product_id=payload.product_id,
        event_pattern=payload.event_pattern,
        target_url=str(payload.target_url),
        secret_reference_id=payload.secret_reference_id,
    )
    db.add(item)
    db.commit()
    return {"id": str(item.id), "created": True}
