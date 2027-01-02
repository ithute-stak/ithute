"""Ithute Identity authorization-code flow. Public client with S256 PKCE."""

from base64 import urlsafe_b64encode
from dataclasses import dataclass, field
from hashlib import sha256
from secrets import token_urlsafe
from time import time
from urllib.parse import urlencode, urlsplit

import httpx
import jwt
from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse, JSONResponse
from . import fingerprint
from .storage import flows, sessions, accounts, expire_batch
from sqlalchemy import select
from ..security import device_type


@dataclass(frozen=True)
class Identity:
    issuer: str
    client_id: str
    public_key: str = field(repr=False)
    origin: str

    def __post_init__(self):
        for value in (self.origin, self.issuer):
            u = urlsplit(value)
            if (
                not u.hostname
                or u.username is not None
                or value != "https://" + u.netloc
                or "\\" in value
            ):
                raise ValueError("HTTPS origin required")
        if not self.client_id or not self.public_key:
            raise ValueError("Missing Identity configuration")

    def verify_logout_signature(self, token):
        """Verify this client's signed input before checking the local event profile."""
        try:
            return jwt.decode_complete(
                token,
                self.public_key,
                algorithms=["RS256"],
                issuer=self.issuer,
                audience=self.client_id,
                options={"strict_aud": True, "require": ["exp", "iat", "sub", "jti"]},
            )
        except (
            jwt.InvalidTokenError,
            ValueError,
            TypeError,
            OverflowError,
            RecursionError,
        ):
            raise ValueError("Invalid logout event") from None

    def exchange(self, code, redirect, flow):
        response = httpx.post(
            self.issuer + "/oauth/token",
            data=dict(
                grant_type="authorization_code",
                code=code,
                client_id=self.client_id,
                redirect_uri=redirect,
                code_verifier=flow.verifier,
            ),
            timeout=8,
            follow_redirects=False,
            trust_env=False,
        )
        response.raise_for_status()
        claims = jwt.decode(
            response.json()["id_token"],
            self.public_key,
            algorithms=["RS256"],
            issuer=self.issuer,
            audience=self.client_id,
            options={
                "strict_aud": True,
                "require": ["sub", "exp", "iat", "nonce", "token_use"],
            },
        )
        if (
            claims["token_use"] != "id"
            or claims["nonce"] != flow.nonce
            or type(claims["exp"]) is not int
            or not claims["sub"]
        ):
            raise ValueError("Invalid assertion")
        return claims["sub"], claims["exp"]


def install(app, login, prefix):
    provider = login.identity
    redirect = provider.origin + prefix + "/callback"
    cookie = "__Host-" + login.product + "-login"
    handoff = cookie + "-ready"
    headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}

    def denied():
        raise HTTPException(401, "Sign-in failed", headers=headers)

    @app.get(prefix + "/start")
    def start(tenant: str):
        if not tenant.strip() or len(tenant) > 256 or not tenant.isprintable():
            denied()
        state, nonce, binding, verifier = [token_urlsafe(32) for _ in range(4)]
        with login.engine.begin() as db:
            expire_batch(db, flows.c.state, int(time()))
            db.execute(
                flows.insert().values(
                    state=fingerprint(state),
                    binding=fingerprint(binding),
                    tenant=tenant,
                    nonce=nonce,
                    verifier=verifier,
                    expires=int(time()) + 300,
                    issuer=provider.issuer,
                    client=provider.client_id,
                )
            )
        challenge = (
            urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
        )
        query = urlencode(
            dict(
                client_id=provider.client_id,
                response_type="code",
                nonce=nonce,
                state=state,
                scope="openid",
                redirect_uri=redirect,
                code_challenge_method="S256",
                code_challenge=challenge,
            )
        )
        response = RedirectResponse(
            provider.issuer + "/oauth/authorize?" + query, 303, headers=headers
        )
        response.set_cookie(
            cookie, binding, secure=True, httponly=True, samesite="lax", max_age=300
        )
        return response

    @app.get(prefix + "/callback")
    def callback(request: Request, code: str = "", state: str = ""):
        binding = request.cookies.get(cookie)
        if not binding or not code or len(code) > 1024 or len(state) != 43:
            denied()
        with login.engine.begin() as db:
            flow = db.execute(
                flows.delete()
                .where(
                    flows.c.state == fingerprint(state),
                    flows.c.binding == fingerprint(binding),
                    flows.c.client == provider.client_id,
                    flows.c.issuer == provider.issuer,
                    flows.c.expires > int(time()),
                )
                .returning(*flows.c)
            ).first()
        if not flow:
            denied()
        try:
            subject, expiry = provider.exchange(code, redirect, flow)
        except (
            jwt.InvalidTokenError,
            httpx.HTTPError,
            KeyError,
            TypeError,
            ValueError,
        ):
            denied()
        issued = login.federated(flow.tenant, provider.issuer, subject, expiry)
        if not issued:
            denied()
        response = RedirectResponse(
            provider.origin + "/?ithute_login=" + login.product, 303, headers=headers
        )
        response.delete_cookie(cookie, secure=True, httponly=True)
        response.set_cookie(
            handoff,
            issued["token"],
            secure=True,
            httponly=True,
            samesite="strict",
            max_age=60,
        )
        return response

    @app.post(prefix + "/finish")
    def finish(request: Request):
        token = request.cookies.get(handoff)
        if request.headers.get("origin") != provider.origin or not token:
            denied()
        fresh = login.prefix + token_urlsafe(32)
        with login.engine.begin() as db:
            if login.security:
                row = db.execute(
                    select(accounts)
                    .join(sessions)
                    .where(
                        sessions.c.fingerprint == fingerprint(token),
                        sessions.c.issuer == provider.issuer,
                        sessions.c.pending_until > int(time()),
                        sessions.c.expires > int(time()),
                        accounts.c.active.is_(True),
                        accounts.c.issuer == provider.issuer,
                        accounts.c.external_id == sessions.c.external_id,
                    )
                    .with_for_update(of=accounts)
                ).first()
                if not row:
                    denied()
                code = request.headers.get("x-product-otp")
                verified = login.security.factor(db, row, code)
                if verified is None:
                    return JSONResponse(
                        {"mfa_required": True}, status_code=401, headers=headers
                    )
            expiry = db.execute(
                sessions.update()
                .where(
                    sessions.c.fingerprint == fingerprint(token),
                    sessions.c.issuer == provider.issuer,
                    sessions.c.pending_until > int(time()),
                    sessions.c.expires > int(time()),
                )
                .values(fingerprint=fingerprint(fresh), pending_until=None)
                .returning(sessions.c.expires)
            ).scalar_one_or_none()
            if login.security and expiry:
                login.security.track(
                    db, row, fingerprint(fresh), device_type(request), "sso", verified
                )
        if not expiry:
            denied()
        response = JSONResponse({"token": fresh, "expires_at": expiry}, headers=headers)
        response.delete_cookie(handoff, secure=True, httponly=True)
        return response
