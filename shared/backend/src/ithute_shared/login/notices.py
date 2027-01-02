"""Product-local inbox. This module has no delivery network or outbound transport."""

import re
from time import time
from uuid import uuid4

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import Boolean, Column, Integer, MetaData, String, Table, select
from sqlalchemy.exc import SQLAlchemyError

from .storage import accounts, sessions
from . import fingerprint

metadata = MetaData(schema="product_login")
preferences = Table(
    "notice_preferences",
    metadata,
    Column("account", String, primary_key=True),
    Column("enabled", Boolean, nullable=False),
)
notices = Table(
    "notices",
    metadata,
    Column("account", String, primary_key=True),
    Column("event", String, primary_key=True),
    Column("id", String, nullable=False),
    Column("title", String, nullable=False),
    Column("body", String, nullable=False),
    Column("created", Integer, nullable=False),
    Column("visible", Boolean, nullable=False),
    Column("read_at", Integer),
)


def _enabled(db, key):
    return db.scalar(select(preferences.c.enabled).filter_by(account=key)) is not False


def _account(db, tenant, subject):
    return db.scalar(
        select(accounts.c.id)
        .filter_by(tenant=tenant, subject=subject, active=True)
        .with_for_update()
    )


class ProductInbox:
    """Only a trusted local producer can post. One event per destination account."""

    def __init__(self, login):
        self.login = login

    def post(self, tenant, subject, event, title, body):
        for value, limit in ((event, 128), (title, 180), (body, 4096)):
            if (
                not isinstance(value, str)
                or not value.strip()
                or len(value) > limit
                or "\x00" in value
            ):
                raise ValueError("Invalid notice")
        with self.login.engine.begin() as db:
            if self.login.organisations and not self.login.organisations.active(
                db, tenant, lock=True
            ):
                raise ValueError("No active destination")
            key = _account(db, tenant, subject)
            if not key:
                raise ValueError("No active destination")
            previous = db.execute(
                select(notices).filter_by(account=key, event=event)
            ).first()
            if previous:
                if previous.visible and (title, body) != (
                    previous.title,
                    previous.body,
                ):
                    raise ValueError("Conflicting event")
                return previous.id if previous.visible else None
            enabled = _enabled(db, key)
            identifier = uuid4().hex
            db.execute(
                notices.insert().values(
                    account=key,
                    event=event,
                    id=identifier,
                    title=title if enabled else "",
                    body=body if enabled else "",
                    created=int(time()),
                    visible=enabled,
                )
            )
            return identifier if enabled else None

    def install(self, app):
        login = self.login
        access = getattr(app.state, "access", None)
        if getattr(access, "_verify", None) is not login:
            raise ValueError("Mismatched inbox")
        headers = {"Cache-Control": "private, no-store"}
        base = f"/api/v1/{login.product}/tenants/{{tenant_id}}/inbox"

        def scope(request: Request, tenant_id: str, grant=Depends(access.authenticate)):
            token = request.headers["authorization"].partition(" ")[2]
            if grant.tenant != tenant_id or not token.startswith(login.prefix):
                raise HTTPException(
                    403, "Local product session required", headers=headers
                )
            try:
                with login.engine.begin() as db:
                    key = _account(db, grant.tenant, grant.subject)
                    if not key or not db.scalar(
                        select(sessions.c.account).where(
                            sessions.c.account == key,
                            sessions.c.fingerprint == fingerprint(token),
                            sessions.c.pending_until.is_(None),
                            sessions.c.expires > int(time()),
                        )
                    ):
                        raise HTTPException(401, "Session unavailable", headers=headers)
                    yield db, key
            except SQLAlchemyError:
                raise HTTPException(503, "Inbox unavailable", headers=headers) from None

        @app.get(base)
        def listing(request: Request, ctx=Depends(scope)):
            db, key = ctx
            visible = (notices.c.account == key, notices.c.visible.is_(True))
            anchors = request.query_params.getlist("before")
            filters = list(visible)
            if anchors:
                if len(anchors) != 1 or not re.fullmatch(r"[0-9a-f]{32}", anchors[0]):
                    raise HTTPException(400, "Invalid notice cursor", headers=headers)
                # Resolve the boundary using this account's visible records only.
                # Posting and acknowledgement also lock this account row.
                boundary = db.execute(
                    select(notices.c.created, notices.c.id)
                    .where(*visible, notices.c.id == anchors[0])
                    .limit(2)
                ).all()
                if len(boundary) != 1:
                    raise HTTPException(404, "Notice unavailable", headers=headers)
                created, identifier = boundary[0]
                filters.append(
                    (notices.c.created < created)
                    | ((notices.c.created == created) & (notices.c.id < identifier))
                )
            rows = (
                db.execute(
                    select(
                        notices.c.id,
                        notices.c.title,
                        notices.c.body,
                        notices.c.created,
                        notices.c.read_at,
                    )
                    .where(*filters)
                    .order_by(notices.c.created.desc(), notices.c.id.desc())
                    .limit(51)
                )
                .mappings()
                .all()
            )
            return JSONResponse(
                {
                    "enabled": _enabled(db, key),
                    "items": [dict(row) for row in rows[:50]],
                    "more": len(rows) > 50,
                },
                headers=headers,
            )

        @app.put(base + "/preferences")
        def configure(enabled: bool, ctx=Depends(scope)):
            db, key = ctx
            if not db.scalar(select(preferences.c.account).filter_by(account=key)):
                db.execute(preferences.insert().values(account=key, enabled=enabled))
            else:
                db.execute(
                    preferences.update()
                    .where(preferences.c.account == key)
                    .values(enabled=enabled)
                )
            return JSONResponse({"enabled": enabled}, headers=headers)

        @app.post(base + "/{identifier}/read")
        def acknowledge(identifier: str, ctx=Depends(scope)):
            db, key = ctx
            match = (
                notices.c.account == key,
                notices.c.id == identifier,
                notices.c.visible.is_(True),
            )
            rows = db.execute(select(notices.c.read_at).where(*match).limit(2)).all()
            if len(rows) != 1:
                raise HTTPException(404, "Notice unavailable", headers=headers)
            seen = rows[0].read_at
            if seen is None:
                seen = int(time())
                db.execute(notices.update().where(*match).values(read_at=seen))
            return JSONResponse({"read_at": seen}, headers=headers)

        app.state.product_inbox_login = login
