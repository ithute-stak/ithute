"""Exchange a product session only through a trusted mailbox credential broker."""

from hashlib import sha256
from fastapi import Depends, HTTPException, Request, Response
from .sessions import COOKIE


def install_exchange(app, sessions, provider, credentials):
    access = provider.install(app, "imail")
    sessions.login_provider = provider

    @app.post("/api/v1/webmail/product-session")
    def exchange(
        request: Request, response: Response, grant=Depends(access.authenticate)
    ):
        token = request.headers["authorization"].partition(" ")[2]
        if (
            not token.startswith(provider.prefix)
            or "imail.mailbox" not in grant.permissions
        ):
            raise HTTPException(403, "Mailbox unavailable")
        binding = credentials(grant.tenant, grant.subject)
        if not binding:
            raise HTTPException(403, "Mailbox unavailable")
        address, password = binding
        owner = sessions.identities.active(address)
        if not owner or (str(owner.tenant_id), str(owner.id)) != (
            grant.tenant,
            grant.subject,
        ):
            raise HTTPException(403, "Mailbox unavailable")
        cookie = sessions.create(
            address, password, delegated=(grant, sha256(token.encode()).hexdigest())
        )
        response.set_cookie(
            COOKIE,
            cookie,
            path="/api/v1/webmail",
            secure=True,
            httponly=True,
            samesite="lax",
        )
        return {"address": address}
