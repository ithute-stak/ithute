"""Opt-in operator-issued registration and recovery for one product database."""

import json
import secrets
from threading import BoundedSemaphore
from time import time

from fastapi import HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy import (
    Column,
    Integer,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    inspect,
    select,
)

from . import ProductSession, fingerprint, password_fields, username
from .storage import accounts, sessions, check, expire_batch
from ..security.storage import schema

metadata = MetaData(schema="product_login")
tickets = Table(
    "account_tickets",
    metadata,
    Column("digest", String, primary_key=True),
    Column("tenant", String, nullable=False),
    Column("purpose", String, nullable=False),
    Column("subject", String, nullable=False),
    Column("name", String, nullable=False),
    Column("account", String),
    Column("expires", Integer, nullable=False, index=True),
    UniqueConstraint("tenant", "purpose", "name"),
)


def initialize(engine, product):
    """Explicit setup only. Existing login and security tables are untouched."""
    check(engine, product)
    with engine.begin() as db:
        tickets.create(db, checkfirst=False)


def cancel_pending(db, account):
    if inspect(db).has_table(tickets.name, schema=schema(db)):
        db.execute(tickets.delete().where(tickets.c.account == account))


class Lifecycle:
    """Issue only after independently verifying the person and tenant."""

    def __init__(self, login, *, lifetime=900, reviewed_withdrawals=None):
        if type(lifetime) is not int or not 60 <= lifetime <= 3600:
            raise ValueError("Invalid ticket lifetime")
        self.login = login
        self.lifetime = lifetime
        self.withdrawal = None
        if reviewed_withdrawals is not None:
            from .withdrawal import ReviewedWithdrawal
            from .withdrawal_policy import WithdrawalPolicy

            self.withdrawal = ReviewedWithdrawal(login, WithdrawalPolicy(reviewed_withdrawals))

    @staticmethod
    def initialize_reviewed_withdrawal(engine):
        """Explicit Identity-only schema addition before configuring withdrawal."""
        from .withdrawal import initialize as initialize_withdrawal

        initialize_withdrawal(engine)

    def _audit(self, db, tenant, subject, action):
        if self.login.security:
            from ..security import record

            record(db, tenant, action, target=subject)

    def _issue(self, db, tenant, subject, name, purpose, account=None):
        now = int(time())
        token = secrets.token_urlsafe(32)
        expire_batch(db, tickets.c.digest, now)
        db.execute(
            tickets.insert().values(
                digest=fingerprint(token),
                tenant=tenant,
                subject=subject,
                name=name,
                purpose=purpose,
                account=account,
                expires=now + self.lifetime,
            )
        )
        self._audit(db, tenant, subject, purpose + ".issued")
        return token

    def invite(self, tenant, name):
        subject = secrets.token_hex(16)
        ProductSession(self.login.product, subject, tenant, frozenset(), 0)
        name = username(name)
        with self.login.engine.begin() as db:
            directory = self.login.organisations
            if directory is not None and not directory.active(db, tenant, lock=True):
                raise ValueError("Account operation unavailable")
            if db.scalar(select(accounts.c.id).filter_by(tenant=tenant, username=name)):
                raise ValueError("Username unavailable")
            db.execute(
                tickets.delete().filter_by(tenant=tenant, name=name, purpose="register")
            )
            return self._issue(db, tenant, subject, name, "register")

    def recover(self, tenant, subject):
        with self.login.engine.begin() as db:
            directory = self.login.organisations
            if directory is not None and not directory.active(db, tenant, lock=True):
                raise ValueError("Account operation unavailable")
            row = db.execute(
                select(accounts)
                .filter_by(tenant=tenant, subject=subject, active=True)
                .with_for_update()
            ).first()
            if not row or not row.digest:
                raise ValueError("Local recovery unavailable")
            cancel_pending(db, row.id)
            return self._issue(db, tenant, subject, row.username, "recover", row.id)

    def redeem(self, tenant, purpose, token, password):
        if (
            purpose not in ("register", "recover")
            or not isinstance(token, str)
            or len(token) != 43
        ):
            raise ValueError("Invalid ticket")
        where = (
            tickets.c.digest == fingerprint(token),
            tickets.c.tenant == tenant,
            tickets.c.purpose == purpose,
        )
        with self.login.engine.begin() as db:
            directory = self.login.organisations
            if directory is not None and not directory.active(db, tenant, lock=True):
                raise ValueError("Account operation unavailable")
            ticket = db.execute(select(tickets).where(*where)).first()
            if not ticket or ticket.expires <= int(time()):
                raise ValueError("Invalid ticket")
            fields = password_fields(password)
            if purpose == "recover":
                row = db.execute(
                    select(accounts)
                    .filter_by(
                        id=ticket.account,
                        tenant=tenant,
                        subject=ticket.subject,
                        active=True,
                    )
                    .with_for_update()
                ).first()
                if not row or not row.digest:
                    raise ValueError("Invalid ticket")
            claimed = db.execute(
                tickets.delete().where(*where, tickets.c.expires > int(time()))
            )
            if claimed.rowcount != 1:
                raise ValueError("Invalid ticket")
            if purpose == "register":
                db.execute(
                    accounts.insert().values(
                        id=secrets.token_hex(16),
                        tenant=tenant,
                        subject=ticket.subject,
                        username=ticket.name,
                        permissions=[],
                        active=True,
                        **fields,
                    )
                )
            else:
                db.execute(
                    accounts.update()
                    .where(accounts.c.id == row.id)
                    .values(failures=0, retry=0, **fields)
                )
                if self.login.security:
                    self.login.security.invalidate(db, row)
                else:
                    db.execute(sessions.delete().where(sessions.c.account == row.id))
            self._audit(db, tenant, ticket.subject, purpose + ".completed")
            return ticket.subject

    def install(self, app):
        """Expose redemption and explicitly configured self-withdrawal only.

        Issuance and account linking stay in the trusted operator process.
        """
        enabled = dict(getattr(app.state, "account_lifecycle", {}))
        if self.login.product in enabled:
            raise ValueError("Account lifecycle already installed")
        enabled[self.login.product] = self.login
        app.state.account_lifecycle = enabled
        if self.withdrawal is not None:
            self.withdrawal.install(app, app.state.access)
        capacity = BoundedSemaphore(2)
        headers = {"Cache-Control": "no-store"}

        @app.post(f"/api/v1/{self.login.product}/auth/account/redeem")
        async def redeem_account(request: Request):
            if (
                request.headers.get("content-type", "").split(";")[0]
                != "application/json"
            ):
                raise HTTPException(415, "JSON required", headers=headers)
            raw = bytearray()
            async for block in request.stream():
                if len(raw) + len(block) > 4096:
                    raise HTTPException(413, "Request too large", headers=headers)
                raw.extend(block)
            if not capacity.acquire(blocking=False):
                raise HTTPException(429, "Busy", headers=headers)
            try:
                data = json.loads(raw)
                if (
                    not isinstance(data, dict)
                    or set(data) != {"tenant", "purpose", "token", "password"}
                    or not all(
                        isinstance(v, str) and 0 < len(v) <= 256 and "\x00" not in v
                        for v in data.values()
                    )
                ):
                    raise ValueError()
                await run_in_threadpool(self.redeem, **data)
            except (ValueError, TypeError, RecursionError, IntegrityError):
                raise HTTPException(
                    400, "Account request rejected", headers=headers
                ) from None
            except SQLAlchemyError:
                # Storage failures can leave the client uncertain about the
                # outcome. Do not expose driver diagnostics or imply that
                # retrying an account code is safe.
                raise HTTPException(
                    503, "Account result unavailable", headers=headers
                ) from None
            finally:
                capacity.release()
            return Response(status_code=204, headers=headers)
