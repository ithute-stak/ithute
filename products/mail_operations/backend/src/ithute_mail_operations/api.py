from types import SimpleNamespace
from uuid import UUID, uuid4
from typing import Literal
from fastapi import Depends, HTTPException, Query, Response
from ithute_shared import ProductSession
from pydantic import BaseModel, Field, SecretStr, UUID4
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from . import storage as m
from .service import QueueSnapshot, serialize, mailbox, sync
from .authentication import recommended_records, normalize_selector
from .queue import _queue_id
from .review_history import checked_states, review_clock
from .desired_state import MAX_REVISION, audit_id, audit_action, receipt


class Create(BaseModel):
    domain_id: UUID
    local_part: str
    display_name: str | None = Field(None, max_length=150)
    password: SecretStr
    quota_bytes: int = Field(5 * 1024**3, ge=100 * 1024**2, le=10 * 1024**4)
    storage_type: m.MailboxStorageType = m.MailboxStorageType.internal
    mail_node_id: UUID | None = None


class Update(BaseModel):
    display_name: str | None = Field(None, max_length=150)
    quota_bytes: int | None = Field(None, ge=100 * 1024**2, le=10 * 1024**4)


class DesiredState(BaseModel, extra="forbid"):
    mailbox_id: UUID
    request_id: UUID4
    expected_revision: int = Field(strict=True, ge=1, le=MAX_REVISION)
    status: Literal["active", "suspended"]


class Review(BaseModel):
    snapshot_id: UUID
    queue_id: str
    action: Literal["retry", "delete"]


class RequestedReview(Review, extra="forbid"):
    queue_id: str = Field(pattern=r"^[0-9A-F]{5,32}$")


class Decision(Review):
    decision: Literal["approved", "rejected"]


def install(app, access, service):
    prefix = "/api/v1/mail_operations/tenants/{tenant_id}"
    item = prefix + "/mailboxes/{mailbox_id}"

    def scoped(permission):
        def session(
            response: Response,
            grant: ProductSession = Depends(access.require(permission)),
        ):
            response.headers["Cache-Control"] = "private, no-store"
            try:
                tenant = UUID(grant.tenant)
                actor = SimpleNamespace(id=UUID(grant.subject))
            except ValueError:
                raise HTTPException(403, "Invalid identity") from None
            with service.sessions() as db:
                stmt = select(m.Account).where(m.Account.tenant_id == tenant)
                if permission in (
                    "mail.manage",
                    "mail.queue.review",
                    "mail.queue.approve",
                ):
                    stmt = stmt.with_for_update()
                if db.scalar(stmt) is None:
                    raise HTTPException(403, "Mail Operations account required")
                yield db, tenant, actor

        return Depends(session)

    read = scoped("mail.read")
    manage = scoped("mail.manage")
    flows = service.workflows()

    @app.get(prefix + "/mailboxes")
    def listing(scope=read):
        db, tenant, _ = scope
        return [
            serialize(row)
            for row in db.scalars(
                select(m.Mailbox)
                .where(m.Mailbox.tenant_id == tenant)
                .order_by(m.Mailbox.address)
            )
        ]

    @app.post(prefix + "/mailboxes", status_code=201)
    def create(payload: Create, scope=manage):
        data = payload.model_dump(exclude={"password"})
        return flows.create_mailbox(
            *scope,
            SimpleNamespace(**data, password=payload.password.get_secret_value()),
        )

    @app.get(item)
    def detail(mailbox_id: UUID, scope=read):
        return serialize(mailbox(*scope[:2], mailbox_id))

    @app.patch(item)
    def update(mailbox_id: UUID, payload: Update, scope=manage):
        return flows.update_mailbox(*scope, mailbox_id, payload)

    @app.post(item + "/suspend")
    def suspend(mailbox_id: UUID, scope=manage):
        return flows.suspend_mailbox(*scope, mailbox_id)

    @app.post(item + "/restore")
    def restore(mailbox_id: UUID, scope=manage):
        row = mailbox(*scope[:2], mailbox_id)
        service.domain(*scope[:2], row.domain_id)
        return flows.restore_mailbox(*scope, mailbox_id)

    @app.post(item + "/archive")
    def archive(mailbox_id: UUID, scope=manage):
        return flows.archive_mailbox(*scope, mailbox_id)

    def pending_state(db, row):
        pending = db.get(m.PendingSync, row.id)
        if (
            pending is None
            or not 1 <= pending.revision <= MAX_REVISION
            or pending.status != row.status.value
            or row.status not in (m.MailboxStatus.active, m.MailboxStatus.suspended)
        ):
            raise HTTPException(409, "Review the current mailbox state")
        return pending

    def saved_change(db, tenant, actor, mailbox_id, request_id):
        event = db.get(m.Audit, audit_id(mailbox_id, request_id))
        if event is None:
            return None
        if (event.tenant_id, event.actor, event.resource) != (tenant, actor.id, str(mailbox_id)):
            raise HTTPException(404, "Mailbox review unavailable")
        try:
            return receipt(event.action, mailbox_id=mailbox_id, tenant_id=tenant, request_id=request_id)
        except ValueError:
            raise HTTPException(409, "Mailbox review unavailable") from None

    @app.get(prefix + "/mailboxes/desired-state/preview")
    def preview_desired_state(address: str = Query(min_length=3, max_length=320), scope=manage):
        # A fresh exact preview never writes, reserves or dispatches anything.
        db, tenant, _ = scope
        row = db.scalar(select(m.Mailbox).where(
            m.Mailbox.tenant_id == tenant, m.Mailbox.address == address.strip().lower()
        ))
        if row is None:
            raise HTTPException(404, "Unknown mailbox")
        pending = pending_state(db, row)
        return dict(mailbox_id=row.id, tenant_id=tenant, address=row.address,
                    status=row.status.value, revision=pending.revision,
                    request_id=uuid4(), sync="pending", dispatched=False)

    @app.post(prefix + "/mailboxes/desired-state")
    def review_desired_state(payload: DesiredState, scope=manage):
        # The same tenant lock serializes old lifecycle endpoints and this
        # reviewed update. An exact prior receipt is resolved before checking
        # current state or optional domain availability; it is historical.
        db, tenant, actor = scope
        row = mailbox(db, tenant, payload.mailbox_id)
        prior = saved_change(db, tenant, actor, row.id, payload.request_id)
        if prior is not None:
            if (prior["expected_revision"], prior["status"]) != (payload.expected_revision, payload.status):
                raise HTTPException(409, "Conflicting mailbox review")
            return prior
        pending = pending_state(db, row)
        if pending.revision != payload.expected_revision or row.status.value == payload.status:
            raise HTTPException(409, "Mailbox state changed; review again")
        if payload.status == "active":
            try:
                service.domain(db, tenant, row.domain_id)
            except OSError:
                raise HTTPException(503, "Domain verification unavailable",
                                    headers={"Cache-Control": "private, no-store"}) from None
        action = audit_action(payload.status, payload.expected_revision)
        result = receipt(action, mailbox_id=row.id, tenant_id=tenant, request_id=payload.request_id)
        row.status = m.MailboxStatus(payload.status)
        try:
            sync(db, row)
            db.add(m.Audit(id=audit_id(row.id, payload.request_id), tenant_id=tenant,
                           actor=actor.id, action=action, resource=str(row.id)))
            db.commit()
        except SQLAlchemyError:
            db.rollback()
            raise HTTPException(503, "Mailbox change unconfirmed; check the saved review",
                                headers={"Cache-Control": "private, no-store"}) from None
        return result

    @app.get(item + "/desired-state/receipt/{request_id}")
    def desired_state_receipt(mailbox_id: UUID, request_id: UUID4, scope=manage):
        db, tenant, actor = scope
        mailbox(db, tenant, mailbox_id)
        result = saved_change(db, tenant, actor, mailbox_id, request_id)
        if result is None:
            raise HTTPException(404, "Mailbox review unavailable")
        return result

    @app.get(prefix + "/nodes/health")
    def health(scope=read):
        return service.health(*scope[:2])

    @app.get(prefix + "/domains/{domain_id}/routing-preview")
    def routes(domain_id: UUID, scope=read):
        return {"published": False, "routes": service.routes(*scope[:2], domain_id)}

    @app.get(prefix + "/domains/{domain_id}/dns-preview")
    def dns(domain_id: UUID, scope=read):
        db, tenant, _ = scope
        domain = service.domain(db, tenant, domain_id)
        try:
            key = service.signing_key(tenant, domain_id) if service.signing_key else None
        except OSError:
            raise HTTPException(503, "Scoped public DKIM key unavailable",
                                headers={"Cache-Control": "private, no-store"}) from None
        if (
            not key
            or (key.tenant_id, key.domain_id) != (tenant, domain_id)
            or not key.public_key_b64
        ):
            raise HTTPException(409, "Scoped public DKIM key required")
        try:
            selector = normalize_selector(key.selector)
        except ValueError as exc:
            raise HTTPException(409, "Invalid DKIM selector") from exc
        return dict(
            published=False,
            records=recommended_records(
                domain.ascii_name, service.mail_hostname, selector, key.public_key_b64
            ),
        )

    def snapshot(tenant):
        try:
            row = service.queue(tenant) if service.queue else None
        except OSError:
            raise HTTPException(503, "Scoped queue unavailable",
                                headers={"Cache-Control": "private, no-store"}) from None
        if (
            not isinstance(row, QueueSnapshot)
            or row.tenant_id != tenant
            or not isinstance(row.id, UUID)
            or not isinstance(row.deferred, (tuple, list))
            or not all(isinstance(q, str) for q in row.deferred)
        ):
            raise HTTPException(503, "Scoped queue unavailable",
                                headers={"Cache-Control": "private, no-store"})
        try:
            keys = [_queue_id(q) for q in row.deferred]
        except HTTPException:
            raise HTTPException(503, "Scoped queue unavailable",
                                headers={"Cache-Control": "private, no-store"}) from None
        if len(set(keys)) != len(keys):
            raise HTTPException(503, "Scoped queue unavailable",
                                headers={"Cache-Control": "private, no-store"})
        return row

    @app.get(prefix + "/queue", response_model=None)
    def queue(scope=scoped("mail.queue.read")):
        row = snapshot(scope[1])
        return dict(snapshot_id=row.id, deferred=[_queue_id(q) for q in row.deferred])

    @app.post(prefix + "/queue/reviews", status_code=202)
    def review(payload: Review, scope=scoped("mail.queue.review")):
        db, tenant, actor = scope
        row = snapshot(tenant)
        key = _queue_id(payload.queue_id)
        if row.id != payload.snapshot_id or key not in {
            _queue_id(q) for q in row.deferred
        }:
            raise HTTPException(409, "Queue snapshot changed")
        previous = db.get(m.QueueReview, (tenant, row.id, key))
        if previous and previous.action != payload.action:
            raise HTTPException(409, "Conflicting review")
        if not previous:
            request = m.QueueReview(
                tenant_id=tenant,
                snapshot_id=row.id,
                queue_id=key,
                action=payload.action,
                actor=actor.id,
                created_at=db.scalar(select(review_clock(db))),
            )
            db.add(request)
            # Bind both rows to one database instant, even across a clock tick.
            db.add(m.Audit(
                tenant_id=tenant, actor=actor.id, resource=key,
                action="queue.review." + payload.action, created_at=request.created_at,
            ))
            db.flush()
            _, status = prior_decision(db, tenant, request)
            if status != "pending":
                raise HTTPException(409, "Existing decision without a request")
            db.commit()
        else:
            _, status = prior_decision(db, tenant, previous)
        return dict(status=status, dispatched=False)

    @app.post(prefix + "/queue/reviews/request")
    def request_review(
        payload: RequestedReview,
        reader: ProductSession = Depends(access.require("mail.queue.read")),
        scope=scoped("mail.queue.review"),
    ):
        db, tenant, actor = scope
        if reader.subject != str(actor.id) or reader.tenant != str(tenant):
            raise HTTPException(403, "Queue session changed")
        existing = db.get(m.QueueReview, (tenant, payload.snapshot_id, payload.queue_id))
        if existing and existing.actor != actor.id:
            raise HTTPException(409, "Another operator requested this review")
        # The existing 202 contract remains intact. No queue operation is invoked.
        try:
            result = review(payload, scope)
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Queue request could not be recorded") from None
        return {**payload.model_dump(), **result, "tenant_id": tenant}

    def prior_decision(db, tenant, request):
        resource = f"{request.snapshot_id}/{request.queue_id}/{request.action}"
        states = checked_states(db, tenant, request.snapshot_id, [request])
        return resource, states[request.queue_id]

    @app.get(prefix + "/queue/reviews/{snapshot_id}/{queue_id}/{action}/receipt")
    def request_receipt(
        snapshot_id: UUID,
        queue_id: str,
        action: Literal["retry", "delete"],
        reader: ProductSession = Depends(access.require("mail.queue.read")),
        scope=scoped("mail.queue.review"),
    ):
        # Observe only the original operator's local record, even during a queue outage.
        db, tenant, actor = scope
        if reader.subject != str(actor.id) or reader.tenant != str(tenant):
            raise HTTPException(403, "Queue session changed")
        if _queue_id(queue_id) != queue_id:
            raise HTTPException(422, "Canonical queue ID required")
        request = db.get(m.QueueReview, (tenant, snapshot_id, queue_id))
        if not request or request.actor != actor.id or request.action != action:
            raise HTTPException(404, "Unknown queue request")
        _, status = prior_decision(db, tenant, request)
        return dict(
            tenant_id=tenant,
            snapshot_id=snapshot_id,
            queue_id=queue_id,
            action=action,
            status=status,
            dispatched=False,
        )

    @app.get(prefix + "/queue/reviews/{snapshot_id}/{queue_id}/{action}/status")
    def decision_status(
        snapshot_id: UUID,
        queue_id: str,
        action: Literal["retry", "delete"],
        reader: ProductSession = Depends(access.require("mail.queue.read")),
        scope=scoped("mail.queue.approve"),
    ):
        # Inspect only the reviewed snapshot. A queue ID can be reused later.
        db, tenant, actor = scope
        if reader.subject != str(actor.id) or reader.tenant != str(tenant):
            raise HTTPException(403, "Queue session changed")
        if _queue_id(queue_id) != queue_id:
            raise HTTPException(422, "Canonical queue ID required")
        request = db.get(m.QueueReview, (tenant, snapshot_id, queue_id))
        if not request:
            raise HTTPException(404, "Unknown queue review")
        if request.actor == actor.id:
            raise HTTPException(403, "Separate reviewer required")
        if request.action != action:
            raise HTTPException(409, "Conflicting review")
        _, status = prior_decision(db, tenant, request)
        return dict(
            tenant_id=tenant, snapshot_id=snapshot_id, queue_id=queue_id,
            action=action, status=status, dispatched=False,
        )

    @app.get(prefix + "/queue/reviews")
    def pending(scope=scoped("mail.queue.approve")):
        db, tenant, actor = scope
        current = snapshot(tenant)
        keys = {_queue_id(q) for q in current.deferred}
        rows = db.scalars(
            select(m.QueueReview)
            .where(
                m.QueueReview.tenant_id == tenant,
                m.QueueReview.snapshot_id == current.id,
                m.QueueReview.actor != actor.id,
            )
            .order_by(m.QueueReview.queue_id)
        ).all()
        visible = [row for row in rows if row.queue_id in keys]
        states = checked_states(db, tenant, current.id, visible)
        return [
            dict(snapshot_id=current.id, queue_id=row.queue_id, action=row.action)
            for row in visible
            if states[row.queue_id] == "pending"
        ]

    @app.post(prefix + "/queue/reviews/decision")
    def decide(payload: Decision, scope=scoped("mail.queue.approve")):
        db, tenant, actor = scope
        key = _queue_id(payload.queue_id)
        request = db.get(m.QueueReview, (tenant, payload.snapshot_id, key))
        if not request:
            raise HTTPException(404, "Unknown queue review")
        if request.actor == actor.id:
            raise HTTPException(403, "Separate reviewer required")
        if request.action != payload.action:
            raise HTTPException(409, "Conflicting review")
        resource, state = prior_decision(db, tenant, request)
        if state == "pending":
            current = snapshot(tenant)
            if current.id != request.snapshot_id or key not in {
                _queue_id(q) for q in current.deferred
            }:
                raise HTTPException(409, "Queue snapshot changed")
            state = payload.decision
            decided_at = db.scalar(select(review_clock(db)))
            if decided_at < request.created_at:
                raise HTTPException(409, "Queue review history requires reconciliation")
            db.add(m.Audit(
                tenant_id=tenant, actor=actor.id, resource=resource,
                action="queue." + state, created_at=decided_at,
            ))
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                raise HTTPException(409, "Queue decision could not be recorded") from None
        elif state != payload.decision:
            raise HTTPException(409, "Decision already recorded")
        return dict(status=state, dispatched=False)
