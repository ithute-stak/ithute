"""Read-only identity for the current product account. No host or SSO requests."""

from time import time

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from . import fingerprint
from .storage import accounts, sessions


def install(app, access, login):
    headers = {"Cache-Control": "private, no-store"}
    path = f"/api/v1/{access.product}/tenants/{{tenant_id}}/account"

    @app.get(path)
    def current_account(
        request: Request, tenant_id: str, session=Depends(access.authenticate)
    ):
        token = request.headers["authorization"].partition(" ")[2]
        if session.tenant != tenant_id or not token.startswith(login.prefix):
            raise HTTPException(403, "Local product session required", headers=headers)
        query = (
            select(
                accounts.c.digest.is_not(None).label("password"),
                accounts.c.issuer,
                accounts.c.external_id.is_not(None).label("linked"),
                sessions.c.issuer.is_not(None).label("federated"),
            )
            .select_from(accounts.join(sessions))
            .where(
                accounts.c.tenant == session.tenant,
                accounts.c.subject == session.subject,
                accounts.c.active.is_(True),
                sessions.c.fingerprint == fingerprint(token),
                sessions.c.pending_until.is_(None),
                sessions.c.expires > int(time()),
            )
        )
        try:
            with login.engine.connect() as db:
                row = db.execute(query).one_or_none()
                if row is None:
                    raise HTTPException(401, "Session unavailable", headers=headers)
                enrolled = False
                if login.security is not None:
                    from ..security.storage import factors

                    enrolled = (
                        db.scalar(
                            select(factors.c.account)
                            .join(accounts, accounts.c.id == factors.c.account)
                            .where(
                                accounts.c.tenant == session.tenant,
                                accounts.c.subject == session.subject,
                            )
                        )
                        is not None
                    )
        except SQLAlchemyError:
            raise HTTPException(
                503, "Account service unavailable", headers=headers
            ) from None
        return JSONResponse(
            {
                "version": 1,
                "product": session.product,
                "tenant": session.tenant,
                "subject": session.subject,
                "method": "sso" if row.federated else "password",
                "password_enabled": row.password,
                "sso_enabled": bool(
                    row.linked
                    and login.identity
                    and row.issuer == login.identity.issuer
                ),
                "mfa_enrolled": enrolled,
                "organisation_enabled": login.organisations is not None,
                "recovery_enabled": bool(
                    row.password
                    and getattr(app.state, "account_lifecycle", {}).get(login.product)
                    is login
                ),
            },
            headers=headers,
        )
