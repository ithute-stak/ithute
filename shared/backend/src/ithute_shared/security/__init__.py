"""Tenant-local controls. The login store remains authoritative for direct grants."""

import re
import secrets
from time import time
from sqlalchemy import select, func
from ..login.storage import accounts as a, sessions as s, check
from ..product_access import ProductSession
from .storage import devices, events, factors, members, initialize, enabled, requests

__all__ = ["ProductSecurity", "initialize"]


def record(db, tenant, action, actor="", target="", reference=""):
    db.execute(
        events.insert().values(
            tenant=tenant,
            at=int(time()),
            action=action,
            actor=actor,
            target=target,
            reference=reference,
        )
    )


def device_type(request):
    agent = request.headers.get("user-agent", "").lower()
    return next(
        (
            name
            for name in ("android", "iphone", "ipad", "windows", "macintosh", "linux")
            if name in agent
        ),
        "other",
    )


class ProductSecurity:
    def __init__(
        self, product, engine, *, roles=None, secret=None, oversight_tenants=()
    ):
        check(engine, product)
        if not enabled(engine):
            raise ValueError("Security tables required")
        self.engine = engine
        self.product = product
        self.secret = secret
        if isinstance(oversight_tenants, str):
            raise ValueError("Expected tenant collection")
        self.oversight = frozenset(oversight_tenants)
        self.roles = {}
        for name, rights in (roles or {}).items():
            grant = ProductSession(product, "role", "local", frozenset(rights), 0)
            if (
                not re.fullmatch("[a-z][a-z0-9_-]{0,63}", name)
                or not rights
                or any(
                    not p.startswith(product + ".") or p.endswith(".step_up")
                    for p in grant.permissions
                )
            ):
                raise ValueError("Expected product-local role")
            self.roles[name] = sorted(grant.permissions)

    def role_permissions(self, db, account):
        row = db.execute(select(members).filter_by(account=account)).first()
        if not row or not row.role or self.roles.get(row.role) != row.permissions:
            return frozenset()
        return frozenset(row.permissions)

    def enrolled(self, tenant, subject):
        with self.engine.connect() as db:
            return (
                db.scalar(
                    select(factors.c.account)
                    .join(a, a.c.id == factors.c.account)
                    .where(a.c.tenant == tenant, a.c.subject == subject)
                )
                is not None
            )

    def enroll(self, tenant, subject, reference):
        """Trusted operator. The seed remains with the product's secret provider."""
        if (
            not reference
            or not self.secret
            or not self.secret(tenant, subject, reference)
        ):
            raise ValueError("Missing authenticator")
        with self.engine.begin() as db:
            row = db.execute(
                select(a)
                .filter_by(tenant=tenant, subject=subject, active=True)
                .with_for_update()
            ).one()
            db.execute(
                factors.insert().values(
                    account=row.id,
                    reference=reference,
                    last_step=-1,
                    failures=0,
                    retry=0,
                )
            )
            self.invalidate(db, row)
            record(db, tenant, "factor.enrolled", target=subject)

    def invalidate(self, db, row):
        db.execute(s.delete().where(s.c.account == row.id))
        db.execute(devices.delete().where(devices.c.account == row.id))
        db.execute(
            requests.update()
            .where(
                requests.c.tenant == row.tenant,
                requests.c.status == "pending",
                (requests.c.target == row.subject)
                | (requests.c.requester == row.subject),
            )
            .values(status="cancelled")
        )

    def factor(self, db, row, code):
        factor = db.execute(
            select(factors).filter_by(account=row.id).with_for_update()
        ).first()
        if not factor:
            return 0
        now = int(time())
        if factor.retry > now:
            return None
        if not code:
            return None
        import pyotp

        secret = (
            self.secret(row.tenant, row.subject, factor.reference)
            if self.secret
            else None
        )
        step = now // 30
        update = factors.update().where(factors.c.account == row.id)
        if (
            not secret
            or not re.fullmatch("[0-9]{6}", code)
            or step <= factor.last_step
            or not pyotp.TOTP(secret).verify(code, for_time=now)
        ):
            count = factor.failures + 1
            db.execute(
                update.values(failures=count, retry=now + 300 if count >= 5 else 0)
            )
            record(
                db,
                row.tenant,
                "factor.blocked" if count >= 5 else "factor.failed",
                row.subject,
            )
            return None
        db.execute(update.values(last_step=step, failures=0, retry=0))
        return 1

    def track(self, db, row, digest, device, method, verified):
        key = secrets.token_hex(16)
        db.execute(
            devices.delete().where(
                devices.c.account == row.id,
                ~devices.c.fingerprint.in_(select(s.c.fingerprint)),
            )
        )
        db.execute(
            devices.insert().values(
                id=key,
                account=row.id,
                fingerprint=digest,
                issued=int(time()),
                device=device,
                method=method,
                verified=verified,
            )
        )
        record(db, row.tenant, "login." + method, row.subject, reference=key)

    def summary(self, tenant):
        if tenant not in self.oversight:
            raise PermissionError("Oversight disabled")
        now = int(time())
        with self.engine.connect() as db:
            counts = dict(
                db.execute(
                    select(events.c.action, func.count())
                    .where(
                        events.c.tenant == tenant,
                        events.c.at >= now - 86400,
                        events.c.at <= now,
                    )
                    .group_by(events.c.action)
                ).all()
            )
            pending = db.scalar(
                select(func.count())
                .select_from(requests)
                .where(
                    requests.c.tenant == tenant,
                    requests.c.status == "pending",
                    requests.c.expires > now,
                )
            )
        return dict(
            product=self.product,
            tenant=tenant,
            at=now,
            failed=sum(
                counts.get(k, 0)
                for k in (
                    "login.failed",
                    "login.blocked",
                    "factor.failed",
                    "factor.blocked",
                )
            ),
            blocked=counts.get("login.blocked", 0) + counts.get("factor.blocked", 0),
            pending=pending,
            revocations=counts.get("session.revoked", 0),
        )
