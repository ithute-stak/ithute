from functools import partial
import re
from types import SimpleNamespace
from uuid import UUID
from typing import Annotated, Literal
from fastapi import Depends, HTTPException, Query, Response
from ithute_shared import ProductSession
from pydantic import BaseModel, Field, ConfigDict, HttpUrl, UUID4, model_validator
from sqlalchemy import select, update
from . import storage as m
from .client_review import DisableClient, disable_reviewed, preview
from .staged_registration import stage_client, staged_receipt
from .reviewed_request import create_reviewed, read_receipt
from . import reviewed_webhook
from .service import (
    owned,
    save,
    submit,
    decide,
    generate,
    Reference,
    enforce_limit,
    audit,
)
from .keys import key_fields, issue_key, owned_keys, revoke_key

Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_.:-]{0,99}$")]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Request(Input):
    product: Name
    justification: str = Field(min_length=15, max_length=1000)


class ReviewedRequest(Request):
    request_id: UUID4


class Decision(Input):
    decision: Literal["approved", "rejected"]


class ScopedDecision(Decision):
    request_id: UUID
    owner_user_id: UUID
    requested_product: Name


class Resource(Input):
    product: Name
    scopes: list[Name] = Field(min_length=1, max_length=50)
    name: str = Field(min_length=2, max_length=100)


class Client(Resource):
    owner_user_id: UUID
    client_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]{1,159}$")


class Registration(Input):
    request_id: UUID
    tenant_id: UUID
    owner_user_id: UUID
    requested_product: Name
    client_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]{1,159}$")
    name: str = Field(min_length=2, max_length=100)
    scopes: list[Name] = Field(min_length=1, max_length=50)


class Key(Resource):
    expires_in_days: int = Field(ge=1, le=3650)


class Hook(Input):
    client: UUID
    event: Name
    target: HttpUrl
    reference_id: UUID

    @model_validator(mode="after")
    def address(self):
        url = self.target
        if url.scheme != "https" or any(
            v is not None for v in (url.username, url.password, url.fragment, url.query)
        ):
            raise ValueError(
                "Use an HTTPS endpoint without credentials, query or fragment"
            )
        return self


class ReviewedHook(Hook):
    request_id: UUID4
    tenant_id: UUID
    owner_user_id: UUID
    # This is the client's requested product, not the response issuer.
    # Keep the shared standalone session's product discriminator intact.
    requested_product: Name

    @model_validator(mode="before")
    @classmethod
    def exact_target(cls, values):
        if isinstance(values, dict):
            reviewed_webhook.canonical_target(values.get("target"))
        return values


def install(app, access, service):
    root = "/api/v1/developer/tenants/{tenant_id}"

    def scoped(permission, *, write=False, admin=False):
        def session(
            response: Response,
            grant: ProductSession = Depends(access.require(permission)),
        ):
            response.headers["Cache-Control"] = "private, no-store"
            if (
                admin
                and not {"platform.owner", "developer.step_up"} <= grant.permissions
            ):
                raise HTTPException(403, "Elevated owner session required")
            try:
                tenant = UUID(grant.tenant)
                actor = SimpleNamespace(id=UUID(grant.subject))
            except ValueError:
                raise HTTPException(403, "Invalid identity") from None
            with service.sessions() as db:
                query = select(m.Account).where(m.Account.tenant_id == tenant)
                if write:
                    query = query.with_for_update()
                if not db.scalar(query):
                    raise HTTPException(403, "Developer account required")
                yield db, tenant, actor

        return Depends(session)

    read = scoped("developer.read")
    keys = scoped("developer.keys", write=True)
    clients = scoped("developer.clients", write=True, admin=True)
    hooks = scoped("developer.webhooks", write=True, admin=True)

    @app.post(root + "/requests", status_code=201)
    def apply(payload: Request, scope=scoped("developer.request", write=True)):
        return submit(service, scope, payload)

    @app.post(root + "/reviewed-requests")
    def apply_reviewed(
        payload: ReviewedRequest, scope=scoped("developer.request", write=True),
        reader: ProductSession = Depends(access.require("developer.read")),
    ):
        check_request_reader(scope, reader)
        return create_reviewed(service, scope, payload)

    @app.get(root + "/reviewed-requests/receipt")
    def reviewed_request_receipt(
        request_id: UUID4, scope=scoped("developer.request", write=True),
        reader: ProductSession = Depends(access.require("developer.read")),
    ):
        check_request_reader(scope, reader)
        return read_receipt(scope, request_id)

    def check_request_reader(scope, reader):
        _, tenant, actor = scope
        if (reader.tenant, reader.subject) != (str(tenant), str(actor.id)):
            raise HTTPException(403, "Request session changed")

    @app.get(root + "/requests")
    def requests(scope=read):
        return list(
            scope[0].scalars(
                owned(scope, m.Request).order_by(m.Request.created_at.desc()).limit(50)
            )
        )

    @app.get(root + "/reviews")
    def queue(scope=scoped("developer.review", admin=True)):
        return list(
            scope[0].scalars(
                select(m.Request).where(
                    m.Request.tenant_id == scope[1], m.Request.status == "pending"
                )
            )
        )

    @app.get(root + "/reviews/pending")
    def pending(scope=scoped("developer.review", admin=True)):
        db, tenant, actor = scope
        rows = db.scalars(
            select(m.Request)
            .where(
                m.Request.tenant_id == tenant,
                m.Request.status == "pending",
                m.Request.owner_user_id != actor.id,
            )
            .order_by(m.Request.created_at, m.Request.id)
            .limit(51)
        ).all()
        return {
            "more": len(rows) > 50,
            "items": [
                dict(
                    id=row.id,
                    tenant_id=tenant,
                    owner_user_id=row.owner_user_id,
                    requested_product=row.product,
                    justification=row.justification,
                )
                for row in rows[:50]
            ],
        }

    @app.post(root + "/reviews/decision")
    def review_pending(
        payload: ScopedDecision,
        scope=scoped("developer.review", write=True, admin=True),
    ):
        result = decide(
            service,
            scope,
            payload.request_id,
            payload.decision,
            expected=(payload.owner_user_id, payload.requested_product),
        )
        return dict(**result, request_id=payload.request_id)

    @app.post(root + "/requests/{key}/decision")
    def review(
        key: UUID,
        payload: Decision,
        scope=scoped("developer.review", write=True, admin=True),
    ):
        return decide(service, scope, key, payload.decision)

    @app.get(root + "/keys")
    def listing(scope=read):
        db, tenant, actor = scope
        return [
            dict(**key_fields(row), product=row.product)
            for row in owned_keys(db, actor, tenant, m.ApiKey)
        ]

    @app.post(root + "/keys", status_code=201)
    def create(payload: Key, scope=keys):
        db, tenant, actor = scope
        grant = service.authorize(db, tenant, actor.id, payload.product, payload.scopes)
        row, raw = issue_key(
            SimpleNamespace(tenant_id=tenant, **payload.model_dump()),
            db,
            actor,
            partial(m.ApiKey, product=payload.product),
            m.AuditLog,
            generate,
            lambda db, t, kind: enforce_limit(db, t, grant.key_limit),
        )
        return dict(**key_fields(row, raw), product=row.product)

    @app.delete(root + "/keys/{key}", status_code=204)
    def revoke(key: UUID, scope=keys):
        db, tenant, actor = scope
        revoke_key(key, db, actor, m.ApiKey, m.AuditLog, tenant)

    def approved_request(scope, request_id):
        db, tenant, actor = scope
        request = db.scalar(
            select(m.Request).where(
                m.Request.tenant_id == tenant,
                m.Request.id == request_id,
            )
        )
        if not request:
            raise HTTPException(404, "Unknown request")
        if actor.id == request.owner_user_id:
            raise HTTPException(403, "Independent operator required")
        if (
            request.status != "approved"
            or request.decided_at is None
            or request.reviewer in (None, request.owner_user_id)
        ):
            raise HTTPException(409, "Independent approval required")
        evidence = db.execute(
            select(m.AuditLog.action, m.AuditLog.actor_user_id)
            .where(
                m.AuditLog.tenant_id == tenant,
                m.AuditLog.resource_type == m.Request.__tablename__,
                m.AuditLog.resource_id == str(request.id),
                m.AuditLog.action.in_(
                    ("access.request", "access.approved", "access.rejected")
                ),
            )
            .limit(3)
        ).all()
        if len(evidence) != 2 or set(evidence) != {
            ("access.request", request.owner_user_id),
            ("access.approved", request.reviewer),
        }:
            raise HTTPException(409, "Approval history requires reconciliation")
        return request

    def approved_client(scope, request_id):
        request = approved_request(scope, request_id)
        grant = service.grant(scope[1], request.owner_user_id, request.product)
        if (
            not isinstance(grant.scopes, frozenset)
            or not grant.scopes
            or any(
                not isinstance(value, str)
                or not re.fullmatch(r"[a-z][a-z0-9_.:-]{0,99}", value)
                for value in grant.scopes
            )
        ):
            raise HTTPException(403, "No permitted scopes")
        return request, grant.scopes

    @app.get(root + "/clients/approval")
    def preview_client(request_id: UUID, scope=scoped("developer.clients", admin=True)):
        request, scopes = approved_client(scope, request_id)
        return dict(
            request_id=request.id,
            tenant_id=request.tenant_id,
            owner_user_id=request.owner_user_id,
            requested_product=request.product,
            scopes=sorted(scopes),
        )

    @app.post(root + "/clients/registration")
    def register_approved(payload: Registration, scope=clients):
        db, tenant, actor = scope
        request, permitted = approved_client(scope, payload.request_id)
        if (tenant, request.owner_user_id, request.product) != (
            payload.tenant_id,
            payload.owner_user_id,
            payload.requested_product,
        ):
            raise HTTPException(409, "Approval details changed")
        if (
            len(set(payload.scopes)) != len(payload.scopes)
            or not payload.name.isprintable()
        ):
            raise HTTPException(422, "Invalid client fields")
        if not set(payload.scopes) <= permitted:
            raise HTTPException(403, "Scope not granted")
        scopes = sorted(payload.scopes)
        # Serialize with legacy registration and disabling via the tenant lock.
        row = db.scalar(
            select(m.Client).where(
                m.Client.tenant_id == tenant, m.Client.client_id == payload.client_id
            )
        )
        action = f"client.register.{request.id}"
        if row is None:
            row = m.Client(
                tenant_id=tenant,
                owner_user_id=request.owner_user_id,
                client_id=payload.client_id,
                name=payload.name,
                product=request.product,
                scopes=scopes,
            )
            key = save(scope, row, action)
        else:
            history = db.execute(
                select(m.AuditLog.action, m.AuditLog.actor_user_id)
                .where(
                    m.AuditLog.tenant_id == tenant,
                    m.AuditLog.resource_type == m.Client.__tablename__,
                    m.AuditLog.resource_id == str(row.id),
                )
                .limit(2)
            ).all()
            if (
                not row.active
                or row.owner_user_id != request.owner_user_id
                or row.product != request.product
                or row.name != payload.name
                or row.scopes != scopes
                or history != [(action, actor.id)]
            ):
                raise HTTPException(409, "Client registration conflict")
            key = row.id
        return dict(
            **payload.model_dump(exclude={"scopes"}),
            id=key,
            scopes=scopes,
            credential_issued=False,
        )

    def check_stage_reader(scope, reader):
        _, tenant, actor = scope
        if reader.tenant != str(tenant) or reader.subject != str(actor.id):
            raise HTTPException(403, "Client session changed")

    @app.post(root + "/clients/staged-registrations")
    def stage_disabled_client(
        payload: Registration, scope=clients,
        reader: ProductSession = Depends(access.require("developer.read")),
    ):
        check_stage_reader(scope, reader)
        request = approved_request(scope, payload.request_id)
        return stage_client(scope, request, payload, approved_client)

    @app.get(root + "/clients/staged-registrations/receipt")
    def read_staged_client(
        request_id: UUID,
        client_id: str = Query(pattern=r"^[a-z0-9][a-z0-9_.-]{1,159}$"),
        scope=clients,
        reader: ProductSession = Depends(access.require("developer.read")),
    ):
        check_stage_reader(scope, reader)
        request = approved_request(scope, request_id)
        return staged_receipt(scope, request, client_id)

    @app.post(root + "/clients", status_code=201)
    def register(payload: Client, scope=clients):
        db, tenant, actor = scope
        service.authorize(
            db, tenant, payload.owner_user_id, payload.product, payload.scopes
        )
        row = m.Client(
            tenant_id=tenant,
            owner_user_id=payload.owner_user_id,
            client_id=payload.client_id,
            name=payload.name,
            product=payload.product,
            scopes=sorted(set(payload.scopes)),
        )
        return {"id": save(scope, row, "client.create")}

    @app.get(root + "/clients")
    def client_list(scope=read):
        return list(scope[0].scalars(owned(scope, m.Client)))

    @app.get(root + "/clients/status")
    def status(client_id: str, scope=scoped("developer.clients", admin=True)):
        return preview(scope, client_id)

    @app.post(root + "/clients/disable")
    def disable_client(payload: DisableClient, scope=clients):
        return disable_reviewed(scope, payload)

    @app.delete(root + "/clients/{key}", status_code=204)
    def disable(key: UUID, scope=clients):
        db, tenant, actor = scope
        row = db.scalar(
            select(m.Client).where(m.Client.tenant_id == tenant, m.Client.id == key)
        )
        if not row:
            raise HTTPException(404, "Unknown client")
        if row.active:
            row.active = False
            db.execute(
                update(m.Subscription)
                .where(
                    m.Subscription.client == row.id, m.Subscription.tenant_id == tenant
                )
                .values(active=False)
            )
            audit(scope, row, "client.disable")
            db.commit()

    @app.get(root + "/webhooks/review-client")
    def webhook_client(
        client_id: UUID, scope=hooks,
        reader: ProductSession = Depends(access.require("developer.read")),
    ):
        check_stage_reader(scope, reader)
        return reviewed_webhook.preview(scope, client_id, approved_client)

    @app.post(root + "/webhooks/staged-registrations")
    def stage_hook(
        payload: ReviewedHook, scope=hooks,
        reader: ProductSession = Depends(access.require("developer.read")),
    ):
        check_stage_reader(scope, reader)
        return reviewed_webhook.stage(service, scope, payload, approved_client)

    @app.get(root + "/webhooks/staged-registrations/receipt")
    def read_hook_receipt(
        request_id: UUID4, scope=hooks,
        reader: ProductSession = Depends(access.require("developer.read")),
    ):
        check_stage_reader(scope, reader)
        return reviewed_webhook.receipt(scope, request_id)

    @app.post(root + "/webhooks", status_code=201)
    def subscribe(payload: Hook, scope=hooks):
        db, tenant, actor = scope
        client = db.scalar(
            select(m.Client).where(
                m.Client.tenant_id == tenant,
                m.Client.id == payload.client,
                m.Client.active.is_(True),
            )
        )
        if not client:
            raise HTTPException(404, "Unknown client")
        permission = "events:" + payload.event
        if permission not in client.scopes:
            raise HTTPException(403, "Event not authorized")
        service.authorize(
            db, tenant, client.owner_user_id, client.product, [permission]
        )
        expected = Reference(
            tenant, client.owner_user_id, client.product, payload.reference_id
        )
        if (
            service.reference(
                tenant, client.owner_user_id, client.product, payload.reference_id
            )
            != expected
        ):
            raise HTTPException(404, "Unknown signing reference")
        row = m.Subscription(
            tenant_id=tenant,
            owner_user_id=client.owner_user_id,
            product=client.product,
            client=client.id,
            event=payload.event,
            target=str(payload.target),
            reference_id=payload.reference_id,
        )
        return {"id": save(scope, row, "webhook.register"), "active": False}

    @app.get(root + "/webhooks")
    def subscriptions(scope=read):
        return list(scope[0].scalars(owned(scope, m.Subscription)))
