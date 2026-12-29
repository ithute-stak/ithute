"""Explicit local sign-in and optional Ithute Identity federation."""

from hashlib import scrypt, sha256
from hmac import compare_digest
import re
import secrets
from time import time
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from fastapi.concurrency import run_in_threadpool
from ..product_access import ProductSession, ProductAccess
from .storage import accounts as a, sessions as s, check, initialize

__all__ = ["ProductLogin", "initialize"]


def fingerprint(value):
    return sha256(value.encode()).hexdigest()


def derive(password, salt):
    return scrypt(
        password.encode(),
        salt=bytes.fromhex(salt),
        n=2**17,
        r=8,
        p=1,
        maxmem=192 * 1024**2,
    ).hex()


def password_fields(password):
    if not isinstance(password, str) or not 12 <= len(password) <= 256:
        raise ValueError("Use 12 to 256 characters")
    salt = secrets.token_hex(16)
    return dict(salt=salt, digest=derive(password, salt))


def username(value):
    value = value.strip().casefold()
    if not value or len(value) > 254 or not value.isprintable():
        raise ValueError("Invalid username")
    return value


class ProductLogin:
    def __init__(self, product, engine, *, identity=None, ttl=1800, legacy=None):
        if (
            not re.fullmatch("[a-z][a-z_]*", product)
            or type(ttl) != int
            or not 60 <= ttl <= 3600
        ):
            raise ValueError("Invalid login configuration")
        check(engine, product)
        self.product = product
        self.engine = engine
        self.identity = identity
        self.ttl = ttl
        self.legacy = legacy
        self.prefix = "local." + product + "."

    def install(self, app, product):
        if self.product != product:
            raise ValueError("Wrong product")
        access = ProductAccess(product, self)
        access.install(app)
        return access

    def provision(
        self, tenant, subject, name, permissions, *, password=None, external_id=None
    ):
        """Trusted operator only. Never called from a sign-in request."""
        grant = ProductSession(self.product, subject, tenant, frozenset(permissions), 0)
        fields = {}
        if password is not None:
            fields.update(password_fields(password))
        if external_id is not None:
            if (
                not self.identity
                or not isinstance(external_id, str)
                or not external_id.strip()
            ):
                raise ValueError("Explicit issuer and subject required")
            fields.update(issuer=self.identity.issuer, external_id=external_id)
        if not fields:
            raise ValueError("Credential required")
        with self.engine.begin() as db:
            db.execute(
                a.insert().values(
                    id=secrets.token_hex(16),
                    tenant=tenant,
                    subject=subject,
                    username=username(name),
                    permissions=sorted(grant.permissions),
                    active=True,
                    **fields,
                )
            )

    def change(self, tenant, subject, *, password=None, permissions=None, active=None):
        fields = {}
        if password is not None:
            fields.update(password_fields(password), failures=0, retry=0)
        if permissions is not None:
            fields["permissions"] = sorted(
                ProductSession(
                    self.product, subject, tenant, frozenset(permissions), 0
                ).permissions
            )
        if active is not None:
            if type(active) != bool:
                raise ValueError("Invalid account status")
            fields["active"] = active
        with self.engine.begin() as db:
            key = db.execute(
                select(a.c.id)
                .filter_by(tenant=tenant, subject=subject)
                .with_for_update()
            ).scalar_one()
            if fields:
                db.execute(a.update().where(a.c.id == key).values(**fields))
            db.execute(s.delete().where(s.c.account == key))

    def _issue(self, db, row, until=None):
        now = int(time())
        expires = now + self.ttl
        if until is not None:
            expires = min(expires, until)
        if not row.active or expires <= now:
            return None
        token = self.prefix + secrets.token_urlsafe(32)
        db.execute(s.delete().where(s.c.expires <= now))
        db.execute(
            s.insert().values(
                fingerprint=fingerprint(token),
                account=row.id,
                pending_until=now + 60 if until is not None else None,
                expires=expires,
                issuer=row.issuer if until else None,
                external_id=row.external_id if until else None,
            )
        )
        return {"token": token, "expires_at": expires}

    def local(self, tenant, name, password):
        with self.engine.begin() as db:
            row = db.execute(
                select(a)
                .filter_by(tenant=tenant, username=username(name))
                .with_for_update()
            ).first()
            now = int(time())
            if row and row.retry > now:
                return None
            candidate = derive(password, row.salt if row and row.salt else "00" * 16)
            if not row or not row.active or not row.digest:
                return None
            update = a.update().where(a.c.id == row.id)
            if not compare_digest(candidate, row.digest):
                count = row.failures + 1
                db.execute(
                    update.values(
                        failures=count,
                        retry=now + min(900, 30 * 2 ** min(5, count - 5))
                        if count >= 5
                        else 0,
                    )
                )
                return None
            db.execute(update.values(failures=0, retry=0))
            return self._issue(db, row)

    def federated(self, tenant, issuer, subject, expires):
        if not self.identity or issuer != self.identity.issuer:
            return None
        with self.engine.begin() as db:
            row = db.execute(
                select(a)
                .filter_by(tenant=tenant, issuer=issuer, external_id=subject)
                .with_for_update()
            ).first()
            return self._issue(db, row, expires) if row else None

    def resolve(self, token):
        if not token.startswith(self.prefix):
            return None
        return self.resolve_digest(fingerprint(token))

    def resolve_digest(self, digest):
        with self.engine.connect() as db:
            row = db.execute(
                select(
                    a,
                    s.c.expires,
                    s.c.issuer.label("source"),
                    s.c.external_id.label("linked"),
                )
                .select_from(a.join(s))
                .where(
                    s.c.fingerprint == digest,
                    s.c.pending_until.is_(None),
                    a.c.active.is_(True),
                    s.c.expires > int(time()),
                )
            ).first()
            if not row:
                return None
            if row.source and (
                not self.identity
                or self.identity.issuer != row.source
                or row.issuer != row.source
                or row.linked != row.external_id
            ):
                return None
            return ProductSession(
                self.product,
                row.subject,
                row.tenant,
                frozenset(row.permissions),
                row.expires,
            )

    async def __call__(self, token):
        if self.legacy and not token.startswith("local."):
            return await self.legacy(token)
        try:
            return await run_in_threadpool(self.resolve, token)
        except SQLAlchemyError:
            raise OSError("Login unavailable") from None

    def logout(self, token):
        with self.engine.begin() as db:
            db.execute(s.delete().where(s.c.fingerprint == fingerprint(token)))
