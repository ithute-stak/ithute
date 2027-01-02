"""Request-scoped access for products without a native session provider."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool


@dataclass(frozen=True, slots=True)
class ProductSession:
    product: str
    subject: str
    tenant: str
    permissions: frozenset[str]
    expires_at: int

    def __post_init__(self):
        for value in (self.subject, self.tenant, self.product):
            if not isinstance(value, str) or not value or value.strip() != value or not value.isprintable():
                raise ValueError("Invalid identity")
        if type(self.expires_at) is not int or not isinstance(self.permissions, frozenset):
            raise ValueError("Invalid grant")
        if not all(isinstance(p, str) and re.fullmatch(r"[a-z][a-z0-9_.-]*", p) for p in self.permissions):
            raise ValueError("Invalid permission")


# Each deployment binds one verifier. It must verify the issuer, credential,
# current membership and revocation itself. No fallback to another provider.
Verifier = Callable[[str], Awaitable[ProductSession | None]]


def _load(path: str, product: str, token: str) -> ProductSession | None:
    # Read on each request so removal takes effect without restarting workers.
    entries = json.loads(Path(path).read_text(encoding="utf-8"))
    matches = []
    if not isinstance(entries, list):
        raise ValueError("Expected session list")
    fingerprint = sha256(token.encode("ascii")).hexdigest()
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("product") != product:
            raise ValueError("Wrong product directory")
        if entry["token_sha256"] == fingerprint:
            matches.append(entry)
    if len(matches) != 1:
        return None
    row = matches[0]
    if row["active"] is not True or not isinstance(row["permissions"], list):
        return None
    return ProductSession(product, row["subject"], row["tenant"],
                          frozenset(row["permissions"]), row["expires_at"])


class ProductAccess:
    def __init__(self, product: str, verify: Verifier | None = None, *, review_other_sessions: bool = False):
        if not re.fullmatch(r"[a-z][a-z_]*", product):
            raise ValueError("Invalid product")
        self.product = product
        self.review_other_sessions = review_other_sessions
        self._verify = verify
        self.licenses = None
        # Explicit local-only settings refuse the ambient compatibility file.
        # Keep legacy direct-app/default behavior and an explicitly supplied
        # verifier unchanged. Never load another product's session file.
        from .login import ProductLogin
        self._path = (
            None if isinstance(verify, ProductLogin) and not getattr(verify, "legacy_sessions_file", True)
            else os.getenv(f"ITHUTE_{product.upper()}_SESSIONS_FILE")
        )

    async def authenticate(self, request: Request) -> ProductSession:
        from .login import ProductLogin
        headers = request.headers.getlist("authorization")
        denied = HTTPException(401, "Authentication required", headers={
            "WWW-Authenticate": "Bearer", "Cache-Control": "no-store"})
        if len(headers) != 1:
            raise denied
        scheme, _, token = headers[0].partition(" ")
        if scheme.lower() != "bearer" or not re.fullmatch(r"[!-~]{1,4096}", token):
            raise denied
        try:
            file_credential = (
                isinstance(self._verify, ProductLogin)
                and self._verify.legacy is None
                and not token.startswith("local.")
            )
            if self._verify is not None and not file_credential:
                session = await self._verify(token)
            elif self._path:
                if not re.fullmatch(self.product + r"\.[A-Za-z0-9_-]{32,256}", token):
                    raise denied
                session = await run_in_threadpool(_load, self._path, self.product, token)
            else:
                session = None
        except (OSError, ValueError, KeyError, TypeError, TimeoutError):
            raise HTTPException(503, "Authentication unavailable", headers={"Cache-Control":"no-store"}) from None
        if not isinstance(session, ProductSession) or session.product != self.product or session.expires_at <= time.time():
            raise denied
        if isinstance(self._verify, ProductLogin) and self._verify.organisations is not None and not token.startswith("local."):
            if not await run_in_threadpool(self._verify.organisations.permits, session.tenant):
                raise denied
        if isinstance(self._verify,ProductLogin) and self._verify.security and not token.startswith("local."):
            if await run_in_threadpool(self._verify.security.enrolled,session.tenant,session.subject):
                raise denied
        return session

    def require(self, permission: str):
        async def authorize(request: Request, tenant_id: str) -> ProductSession:
            session = await self.authenticate(request)
            if session.tenant != tenant_id or permission not in session.permissions:
                raise HTTPException(403, "Access denied", headers={"Cache-Control":"no-store"})
            if self.licenses is not None and not self.licenses.permits(session.tenant, permission):
                raise HTTPException(403, "Feature unavailable", headers={"Cache-Control":"no-store"})
            return session
        return authorize

    def install(self, app: FastAPI):
        app.state.access = self
        from .login import ProductLogin
        if isinstance(self._verify, ProductLogin):
            from .login.routes import install
            install(app, self, self._verify)
            if self._verify.organisations is not None:
                self._verify.organisations.install(app, self)

        @app.get(f"/api/v1/{self.product}/session")
        async def current(request: Request):
            from fastapi.responses import JSONResponse

            session = await self.authenticate(request)
            headers = {"Cache-Control": "private, no-store"}
            if (
                isinstance(self._verify, ProductLogin)
                and getattr(app.state, "product_inbox_login", None) is self._verify
                and request.headers["authorization"].partition(" ")[2].startswith(self._verify.prefix)
            ):
                headers["X-Ithute-Inbox"] = "v1"
            return JSONResponse({
                "product": session.product, "subject": session.subject,
                "tenant": session.tenant, "permissions": sorted(session.permissions),
                "expires_at": session.expires_at,
            }, headers=headers)
