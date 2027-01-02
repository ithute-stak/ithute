"""Composition for an independent, single-provider hosted mail server."""

import hashlib
import imaplib
import ssl
from contextlib import asynccontextmanager, suppress

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field, SecretStr
from redis import Redis, RedisError

from ..auth.hosted import HostedSessions
from ..auth.limits import LoginLimits, SecurityControlUnavailable
from ..configuration import HostedConfig as Config
from ..errors import WebmailError
from .mail import register


class MailboxArchive:
    """Protect a recovery entry with an independent archive key and its identity."""

    def __init__(self, key: bytes):
        self._box = Fernet(key)

    @staticmethod
    def _header(identity: str) -> bytes:
        if not identity or "\x00" in identity:
            raise ValueError("Missing or invalid archive identity")
        return b"imail-archive-v1\x00" + identity.encode() + b"\x00"

    def seal(self, identity: str, content: bytes) -> bytes:
        return self._box.encrypt(self._header(identity) + content)

    def open(self, identity: str, entry: bytes) -> bytes:
        prefix = self._header(identity)
        try:
            content = self._box.decrypt(entry)
        except InvalidToken:
            raise ValueError("Invalid mailbox archive") from None
        if not content.startswith(prefix):
            raise ValueError("Mailbox archive identity mismatch")
        return content[len(prefix) :]


class Login(BaseModel):
    address: EmailStr
    password: SecretStr = Field(min_length=1, max_length=4096)
    remember_me: bool = False


def close(client):
    with suppress(OSError, imaplib.IMAP4.error):
        client.logout()


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def build(cfg: Config, *, store=None, connect=None):
    cipher = Fernet(cfg.key)
    db = (
        store
        if store is not None
        else Redis.from_url(
            cfg.redis_url,
            decode_responses=True,
            socket_timeout=5,
            socket_connect_timeout=5,
        )
    )

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            if store is None:
                db.close()

    app = FastAPI(title="iMail", lifespan=lifespan)
    router = APIRouter(prefix="/api/v1/webmail")
    cookie = "__Host-imail"

    def imap(address, password, host=None, port=None):
        client = imaplib.IMAP4_SSL(
            cfg.webmail_imap_host,
            cfg.webmail_imap_port,
            ssl_context=ssl.create_default_context(),
            timeout=cfg.webmail_transport_timeout_seconds,
        )
        try:
            client.login(address, password)
        except Exception:
            close(client)
            raise
        return client

    transport = connect or imap

    def redis():
        return db

    sessions = HostedSessions(
        close,
        transport,
        redis,
        lambda *a, **k: sessions.authenticate(*a, **k),
        lambda v: cipher.decrypt(v.encode()).decode(),
        lambda v: cipher.encrypt(v.encode()).decode(),
        digest,
        cfg,
    )
    limits = LoginLimits(redis, cfg)

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        headers = request.headers
        if "x-imail-account-id" in headers or "x-imail-account-request" in headers:
            return JSONResponse({"detail": "Unknown account"}, status_code=403)
        if request.method not in ("GET", "HEAD", "OPTIONS") and (
            headers.get("origin", str(request.base_url).rstrip("/"))
            != str(request.base_url).rstrip("/")
            or headers.get("sec-fetch-site") == "cross-site"
        ):
            return JSONResponse({"detail": "Invalid origin"}, status_code=403)
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "private, no-store"
        return response

    def unavailable(request, exc):
        return JSONResponse({"detail": "Mail service unavailable"}, status_code=503)

    for error in (
        RedisError,
        SecurityControlUnavailable,
        imaplib.IMAP4.error,
        OSError,
        WebmailError,
    ):
        app.add_exception_handler(error, unavailable)

    def resolve(token):
        try:
            return sessions.session_credentials(token)
        except (WebmailError, InvalidToken) as exc:
            if isinstance(exc.__cause__, RedisError):
                raise HTTPException(503, "Session store unavailable") from exc
            raise HTTPException(401, "Sign in required") from exc

    def credentials(request, token):
        return resolve(token)

    @router.post("/external/auto-session", status_code=204)
    def hosted_provider():
        return Response(status_code=204)

    @router.post("/session")
    def login(payload: Login, request: Request, response: Response):
        address = str(payload.address).lower()
        ip = request.client.host if request.client else "unknown"
        allowed, retry = limits.webmail_login_allowed(address, ip)
        if not allowed:
            raise HTTPException(
                429, "Try again later", headers={"Retry-After": str(retry)}
            )
        try:
            token = sessions.create_session(
                address,
                payload.password.get_secret_value(),
                remember_me=payload.remember_me,
            )
        except imaplib.IMAP4.abort:
            raise
        except imaplib.IMAP4.error as exc:
            limits.record_webmail_login_failure(address, ip)
            raise HTTPException(401, "Invalid credentials") from exc
        limits.clear_webmail_login_failures(address, ip)
        response.set_cookie(
            cookie,
            token,
            secure=True,
            httponly=True,
            samesite="lax",
            max_age=30 * 86400 if payload.remember_me else None,
        )
        return {"address": address}

    @router.get("/session")
    def current(request: Request):
        return {"address": resolve(request.cookies.get(cookie))[0]}

    @router.delete("/session", status_code=204)
    def logout(request: Request):
        if token := request.cookies.get(cookie):
            sessions.delete_session(token)
        response = Response(status_code=204)
        response.delete_cookie(cookie, secure=True, httponly=True)
        return response

    register(
        router,
        cfg,
        redis,
        transport,
        close,
        sessions,
        cookie,
        credentials,
        lambda token: digest(resolve(token)[0]),
    )
    app.include_router(router)
    if cfg.web_root:
        app.mount("/webmail/mobile", StaticFiles(directory=cfg.web_root, html=True))

        @app.get("/", include_in_schema=False)
        def home():
            return RedirectResponse("/webmail/mobile/")

    return app
