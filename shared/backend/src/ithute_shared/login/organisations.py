"""Opt-in local organisation registry. Existing account rows own membership."""

from fastapi import Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import Boolean, Column, MetaData, String, Table, inspect, select
from sqlalchemy.exc import SQLAlchemyError

from .storage import accounts, sessions, check
from .lifecycle import tickets
from ..security.storage import schema

metadata = MetaData(schema="product_login")
organisations = Table(
    "organisations",
    metadata,
    Column("tenant", String, primary_key=True),
    Column("name", String, nullable=False),
    Column("active", Boolean, nullable=False),
)


def initialize(engine, product):
    check(engine, product)
    with engine.begin() as db:
        organisations.create(db, checkfirst=False)


def _validate(value):
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= 256
        or value != value.strip()
        or not value.isprintable()
    ):
        raise ValueError("Invalid organisation field")
    return value


class Organisations:
    """Bound to one login database. Only trusted operators can create or pause tenants."""

    def __init__(self, engine, product):
        check(engine, product)
        self.engine = engine
        self.product = product
        with engine.connect() as db:
            db.execute(select(organisations.c.tenant).limit(0))

    def _audit(self, db, tenant, action):
        from ..security import record
        from ..security.storage import events

        if inspect(db).has_table(events.name, schema=schema(db)):
            record(db, tenant, action)

    def create(self, tenant, name):
        with self.engine.begin() as db:
            db.execute(
                organisations.insert().values(
                    tenant=_validate(tenant), name=_validate(name), active=True
                )
            )
            self._audit(db, tenant, "organisation.created")

    def set_active(self, tenant, active):
        if type(active) is not bool:
            raise ValueError("Invalid status")
        with self.engine.begin() as db:
            row = db.execute(
                select(organisations).filter_by(tenant=tenant).with_for_update()
            ).one()
            if row.active == active:
                return
            db.execute(
                organisations.update()
                .where(organisations.c.tenant == tenant)
                .values(active=active)
            )
            if not active:
                ids = select(accounts.c.id).where(accounts.c.tenant == tenant)
                # A paused organisation must not retain a session device
                # after the corresponding session is retired. Security is
                # optional and uses the same scoped account ownership.
                from ..security.storage import devices

                if inspect(db).has_table(devices.name, schema=schema(db)):
                    db.execute(devices.delete().where(devices.c.account.in_(ids)))
                db.execute(sessions.delete().where(sessions.c.account.in_(ids)))
                if inspect(db).has_table(tickets.name, schema=schema(db)):
                    db.execute(tickets.delete().where(tickets.c.tenant == tenant))
            self._audit(
                db, tenant, "organisation.resumed" if active else "organisation.paused"
            )

    def active(self, db, tenant, *, lock=False):
        query = select(organisations.c.active).where(organisations.c.tenant == tenant)
        if lock:
            query = query.with_for_update(read=True)
        return db.scalar(query) is True

    def permits(self, tenant):
        try:
            with self.engine.connect() as db:
                return self.active(db, tenant)
        except SQLAlchemyError:
            return False

    def install(self, app, access):
        @app.get(f"/api/v1/{self.product}/tenants/{{tenant_id}}/organisation")
        def current(tenant_id: str, session=Depends(access.authenticate)):
            headers = {"Cache-Control": "private, no-store"}
            if session.tenant != tenant_id:
                raise HTTPException(403, "Access denied", headers=headers)
            with self.engine.connect() as db:
                name = db.scalar(
                    select(organisations.c.name).filter_by(
                        tenant=tenant_id, active=True
                    )
                )
            if not name:
                raise HTTPException(403, "Access denied", headers=headers)
            return JSONResponse(
                {"tenant": tenant_id, "name": name, "product": self.product},
                headers=headers,
            )
