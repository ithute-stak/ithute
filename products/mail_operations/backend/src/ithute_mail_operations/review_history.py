"""Reconcile saved queue requests and decisions without consulting a transport."""

from fastapi import HTTPException
from sqlalchemy import and_, func, select
from sqlalchemy.orm import aliased

from .storage import Audit, QueueReview


def checked_states(db, tenant, snapshot_id, requests):
    """Batch-check the exact same historical identities required by offline recovery."""
    if not requests:
        return {}
    conflict = HTTPException(409, "Queue review history requires reconciliation")
    by_key = {row.queue_id: row for row in requests}
    # A legacy request audit lacks a snapshot. Only a one-to-one match on the
    # tenant, queue ID and instant can establish which request it describes.
    review = QueueReview
    other = aliased(QueueReview)
    matches = (
        select(func.count())
        .select_from(other)
        .where(
            other.tenant_id == review.tenant_id,
            other.queue_id == review.queue_id,
            other.created_at == review.created_at,
        )
        .correlate(review)
        .scalar_subquery()
    )
    evidence = (
        select(review.queue_id, Audit.actor, Audit.action, matches)
        .select_from(review)
        .join(
            Audit,
            and_(
                Audit.tenant_id == review.tenant_id,
                Audit.resource == review.queue_id,
                Audit.created_at == review.created_at,
                Audit.action.startswith("queue.review."),
            ),
        )
        .where(review.tenant_id == tenant, review.snapshot_id == snapshot_id)
    )
    prefix = str(snapshot_id) + "/"
    if len(requests) == 1:
        key = requests[0].queue_id
        evidence = evidence.where(review.queue_id == key)
        prefix += key + "/"
    states = {}
    for key, actor, action, count in db.execute(evidence):
        if key not in by_key:
            continue
        row = by_key[key]
        if (
            count != 1
            or key in states
            or row.actor != actor
            or row.action not in ("retry", "delete")
            or action != "queue.review." + row.action
        ):
            raise conflict
        states[key] = "pending"
    if states.keys() != by_key.keys():
        raise conflict

    events = select(Audit).where(
        Audit.tenant_id == tenant, Audit.resource.startswith(prefix)
    )
    for event in db.scalars(events):
        key = event.resource.split("/", 2)[1]
        if key not in by_key:
            continue
        request = by_key[key]
        if (
            states[key] != "pending"
            or event.action not in ("queue.approved", "queue.rejected")
            or event.resource != f"{snapshot_id}/{key}/{request.action}"
            or event.actor == request.actor
            or event.created_at < request.created_at
        ):
            raise conflict
        states[key] = event.action.split(".")[1]
    return states
