from sqlalchemy import select


def save_context(db, payload, IthuteSupportContext):
    row = db.scalar(
        select(IthuteSupportContext).where(
            IthuteSupportContext.support_ticket_id == payload.support_ticket_id
        )
    )
    if row is None:
        row = IthuteSupportContext(support_ticket_id=payload.support_ticket_id)
        db.add(row)
    row.product_id = payload.product_id
    row.organization_ref = payload.organization_ref
    row.user_ref = payload.user_ref
    row.trace_id = payload.trace_id
    row.deployment_id = payload.deployment_id
    row.context_json = payload.context
    db.commit()
    db.refresh(row)
    return {"id": str(row.id), "support_ticket_id": str(row.support_ticket_id)}
