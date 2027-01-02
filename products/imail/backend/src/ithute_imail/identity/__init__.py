"""Uvicorn factory for database-backed hosted and provider mailboxes."""

import imaplib
import logging
import os
import ssl
from contextlib import asynccontextmanager
from types import SimpleNamespace
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import EmailStr, TypeAdapter
from redis import Redis, RedisError
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError, SQLAlchemyError

from ..auth.accounts import ACCOUNT_COOKIE
from ..auth.hosted import HostedSessions
from ..auth.limits import LoginLimits, SecurityControlUnavailable
from ..business.relay import ReminderRelay
from ..business.service import Business
from ..configuration import ServiceConfig, _required
from ..errors import WebmailError
from ..hosted import session
from ..inbox.providers import ExternalWebmailError
from ..persistence.database import MailDatabase
from ..persistence.identity import IdentityRepository
from ..persistence.models import Mailbox, MailboxStatus, MailboxStorageType
from ..standalone.mail import register
from ..standalone.runtime import close, digest
from ..workers import push, service
from ..workers.realtime import Realtime, SocketScope
from . import providers
from .office_availability import OfficeAvailability
from .sessions import COOKIE, Sessions, current_request


def create_app(*, office=None, ledger=None, login_provider=None, delegated_mailbox=None):
    return build(
        ServiceConfig.from_env(),
        office=office,
        ledger=ledger,
        login_provider=login_provider,
        delegated_mailbox=delegated_mailbox,
        business_key=os.getenv("IMAIL_BUSINESS_KEY"),
        totals_url=os.getenv("IMAIL_TOTALS_URL"),
        relay=ReminderRelay.configured(),
        origin=_required(os.environ, "IMAIL_PUBLIC_ORIGIN"),
        credential_key=_required(os.environ, "IMAIL_CREDENTIAL_KEY"),
    )


def audit(db, *, action, address, outcome, **kwargs):
    logging.getLogger("imail.security").info(
        "%s %s mailbox=%s", action, outcome, digest(address)
    )


def cipher(key):
    box = Fernet(key)

    def encrypt(value):
        return box.encrypt(value.encode()).decode()

    def decrypt(value):
        try:
            return box.decrypt(value.encode()).decode()
        except InvalidToken as exc:
            raise ValueError("Invalid protected value") from exc

    return encrypt, decrypt


def build(
    config,
    *,
    origin,
    credential_key,
    connect=None,
    record=audit,
    business_key=None,
    totals_url=None,
    relay=None,
    office=None,
    ledger=None,
    login_provider=None,
    delegated_mailbox=None,
):
    url = urlsplit(origin)
    if (
        url.scheme != "https"
        or not url.hostname
        or url.username is not None
        or origin != "https://" + url.netloc
    ):
        raise ValueError("IMAIL_PUBLIC_ORIGIN must be an HTTPS origin")
    cfg = config.mail

    def key_bytes(key):
        return key.encode() if isinstance(key, str) else key

    if key_bytes(credential_key) == key_bytes(cfg.key):
        raise ValueError("Use separate session and credential keys")
    session_encrypt, session_decrypt = cipher(cfg.key)
    encrypt, decrypt = cipher(credential_key)
    database = MailDatabase(config)
    business = None
    if business_key or totals_url or ledger or relay:
        target = urlsplit(totals_url or "")
        if (
            not business_key
            or target.scheme not in ("http", "https")
            or not target.hostname
            or target.username
            or target.query
            or target.fragment
        ):
            raise ValueError(
                "Business requires IMAIL_BUSINESS_KEY and IMAIL_TOTALS_URL"
            )
        if key_bytes(business_key) in (key_bytes(cfg.key), key_bytes(credential_key)):
            raise ValueError("Use an independent business encryption key")
        business = Business(
            database, *cipher(business_key), totals_url.rstrip("/"), relay, ledger
        )
    store = Redis.from_url(
        cfg.redis_url, decode_responses=True, socket_timeout=5, socket_connect_timeout=5
    )
    settings = SimpleNamespace(
        **vars(cfg),
        webmail_session_cookie_name=COOKIE,
        migration_enabled=False,
        cookie_secure=True,
        cookie_samesite="lax",
        frontend_url=origin,
        external_cookie_path="/api/v1/webmail",
    )

    office_availability = (
        OfficeAvailability(office, transient=(OperationalError,), invalid=(ProgrammingError,))
        if office else None
    )

    def ready():
        with database.engine.connect():
            store.ping()
        if office_availability:
            office_availability.startup()

    @asynccontextmanager
    async def lifespan(app):
        try:
            await run_in_threadpool(ready)
            yield
        finally:
            store.close()
            database.close()
            if office:
                office.close()

    def imap(address, password, host=None, port=None):
        client = imaplib.IMAP4_SSL(
            cfg.webmail_imap_host,
            cfg.webmail_imap_port,
            ssl_context=ssl.create_default_context(),
            timeout=cfg.webmail_transport_timeout_seconds,
        )
        try:
            client.login(address, password)
        except (imaplib.IMAP4.error, OSError):
            close(client)
            raise
        return client

    def redis():
        return store

    transport = connect or imap
    hosted = HostedSessions(
        close,
        transport,
        redis,
        lambda *a, **kw: hosted.authenticate(*a, **kw),
        session_decrypt,
        session_encrypt,
        digest,
        settings,
    )
    sessions = Sessions(hosted, IdentityRepository(database), store)
    limits = LoginLimits(redis, settings)
    security = {
        "settings": settings,
        "get_db": database.get_db,
        "SecurityControlUnavailable": SecurityControlUnavailable,
        "record_webmail_security_event": record,
        "clear_webmail_login_failures": limits.clear_webmail_login_failures,
        "record_webmail_login_failure": limits.record_webmail_login_failure,
        "webmail_login_allowed": limits.webmail_login_allowed,
    }
    app = FastAPI(title="iMail", lifespan=lifespan)
    api = APIRouter()
    mail_router = APIRouter(prefix="/webmail")
    realtime = Realtime(settings, sessions, transport)
    browser = push.build(sessions, store, transport, session_encrypt, session_decrypt)
    app.add_middleware(SocketScope)
    mail = register(
        mail_router,
        settings,
        redis,
        transport,
        close,
        hosted,
        COOKIE,
        sessions.resolve,
        lambda token: digest(sessions.resolve(current_request.get(), token)[0]),
        runtime=realtime,
        business=business,
    )
    addresses = TypeAdapter(EmailStr)

    def normalize(value):
        return str(addresses.validate_python(value)).lower()

    login = session.bind(
        **security,
        Mailbox=Mailbox,
        MailboxStatus=MailboxStatus,
        MailboxStorageType=MailboxStorageType,
        MailNode=None,
        WebmailError=WebmailError,
        account_registry=sessions.registry,
        create_session=sessions.create,
        delete_session=sessions.delete,
        session_credentials=sessions.credentials,
        call_scoped_credentials=sessions.resolve,
        resolve_transport=lambda db, address: {},
        contact_store=None,
        folders=mail.folders,
        messages=mail.messages,
        normalize_destination=normalize,
        imail_push=browser,
    )
    api.include_router(login.router)
    if business:
        business.install(mail_router, settings, sessions.resolve, realtime.send)
    api.include_router(mail_router)
    external, remote, connected, credentials = providers.install(
        api,
        settings=settings,
        database=database,
        sessions=sessions,
        hosted=mail,
        store=store,
        security=security,
        encrypt=encrypt,
        decrypt=decrypt,
        session_encrypt=session_encrypt,
        session_decrypt=session_decrypt,
    )
    if office:
        from .office import install

        install(api, office, database, sessions, external, availability=office_availability)
    realtime.install(api, mail, external, remote)
    app.state.workers = service.Workers(
        api,
        settings,
        database,
        store,
        sessions,
        mail,
        connected,
        credentials,
        realtime,
        browser,
        encrypt,
        decrypt,
        business,
    )
    app.include_router(api, prefix="/api/v1")
    if login_provider is not None or delegated_mailbox is not None:
        if login_provider is None or delegated_mailbox is None:
            raise ValueError("Both login and delegated mailbox providers required")
        from .exchange import install_exchange
        install_exchange(app,sessions,login_provider,delegated_mailbox)

    def unavailable(request, exc):
        return JSONResponse({"detail": "Mail service unavailable"}, status_code=503)

    for error in (
        RedisError,
        SecurityControlUnavailable,
        SQLAlchemyError,
        OSError,
        WebmailError,
        imaplib.IMAP4.error,
    ):
        app.add_exception_handler(error, unavailable)

    @app.exception_handler(IntegrityError)
    def conflict(request, exc):
        return JSONResponse(
            {"detail": "Conflicting or referenced mailbox record"}, status_code=409
        )

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        context = current_request.set(request)
        try:
            return await dispatch(request, call_next, sessions, origin, external)
        except (ExternalWebmailError, RedisError, WebmailError) as exc:
            return unavailable(request, exc)
        finally:
            current_request.reset(context)

    if cfg.web_root:
        app.mount("/webmail/mobile", StaticFiles(directory=cfg.web_root, html=True))

        @app.get("/", include_in_schema=False)
        def root():
            return RedirectResponse("/webmail/mobile/")

    return app


async def dispatch(request, call_next, sessions, origin, external):
    h = request.headers
    path = request.url.path.removeprefix("/api/v1/webmail/")
    token = request.cookies.get(COOKIE)
    flag = h.get("x-imail-account-request")
    selector = h.get("x-imail-account-id")
    management = path == "accounts" or path.startswith("accounts/")

    def deny(status=403):
        return JSONResponse(
            {"detail": "Mailbox request denied"},
            status_code=status,
            headers={"Cache-Control": "no-store"},
        )

    if request.method not in ("GET", "HEAD", "OPTIONS") and (
        h.get("origin", origin) != origin or h.get("sec-fetch-site") == "cross-site"
    ):
        return deny()
    if selector is not None or flag is not None:
        if (
            flag != "1"
            or len(h.getlist("x-imail-account-request")) != 1
            or len(h.getlist("x-imail-account-id")) > 1
        ):
            return deny()
        if management:
            if selector is not None:
                return deny()
        elif (
            not selector
            or path.startswith(("external/", "connected-accounts/oauth/"))
            or (path == "session" and request.method != "GET")
        ):
            return deny()
    if management or selector is not None:
        try:
            await run_in_threadpool(sessions.selected, token)
        except WebmailError:
            return deny(401)
        except (SQLAlchemyError, RedisError):
            return deny(503)
    response = await call_next(request)
    if (
        path in ("session","product-session")
        and request.method == "POST"
        and response.status_code == 200
        and token
    ):
        try:
            registry = request.cookies.get(ACCOUNT_COOKIE)
            if registry:
                await run_in_threadpool(sessions.registry.revoke_registry, registry)
        except WebmailError:
            pass
        await run_in_threadpool(sessions.delete, token)
    if (
        path in ("session","product-session")
        and request.method in ("POST", "DELETE")
        and response.status_code < 300
    ):
        # Never allow a new primary user to import a previous external login.
        name = COOKIE + "_external"
        if old := request.cookies.get(name):
            await run_in_threadpool(external.delete_session, old)
            response.delete_cookie(
                name, secure=True, httponly=True, path="/api/v1/webmail"
            )
        if request.method == "DELETE":
            response.delete_cookie(
                COOKIE, secure=True, httponly=True, path="/api/v1/webmail"
            )
    if path == "external/session" and request.method == "DELETE":
        response.delete_cookie(
            COOKIE + "_external", secure=True, httponly=True, path="/api/v1/webmail"
        )
    response.headers["Cache-Control"] = "private, no-store"
    return response
