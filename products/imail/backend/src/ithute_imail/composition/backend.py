"""Compose an embedded or dedicated iMail API from the same providers."""

from collections.abc import Callable
from dataclasses import dataclass, fields

from fastapi import APIRouter, FastAPI, Request

from ..runtime import MailEvents, lifespan_for
from .routes import install
from .schema import preserve_business_schema


@dataclass(frozen=True, kw_only=True)
class MailRouters:
    """Require every core route group. Office is a separately supplied product."""

    webmail: APIRouter
    webmail_connected_accounts: APIRouter
    webmail_productivity: APIRouter
    webmail_compose_tools: APIRouter
    webmail_migration_center: APIRouter
    external_webmail_counts: APIRouter
    external_webmail_rich_alias: APIRouter
    external_webmail_smart: APIRouter
    external_webmail: APIRouter
    external_webmail_rich: APIRouter
    external_webmail_known: APIRouter
    external_webmail_register: APIRouter
    external_webmail_preferences: APIRouter
    webmail_drafts_plus: APIRouter
    webmail_content: APIRouter
    external_webmail_events: APIRouter
    webmail_events: APIRouter
    office_cloud: APIRouter | None = None

    def __post_init__(self):
        for item in fields(self):
            router = getattr(self, item.name)
            if item.name == "office_cloud" and router is None:
                continue
            if not isinstance(router, APIRouter) or not router.routes:
                raise ValueError(f"Missing iMail routes for {item.name}")


@dataclass(frozen=True, kw_only=True)
class MailBackend:
    routers: MailRouters
    events: MailEvents
    services: Callable
    start_scheduler: Callable

    def install(self, target: APIRouter) -> None:
        install(target, **vars(self.routers))

    def lifespan(self, app: FastAPI):
        return lifespan_for(
            services=self.services, start_scheduler=self.start_scheduler
        )(app)

    def create_app(self, *, configure_security: Callable[[FastAPI], None]) -> FastAPI:
        """Build only iMail. The caller supplies the deployment's security boundary."""
        app = FastAPI(title="iMail", lifespan=self.lifespan)
        router = APIRouter()
        self.install(router)
        app.include_router(router, prefix="/api/v1")
        preserve_business_schema(app, dedicated=True)

        @app.middleware("http")
        async def notify(request: Request, call_next):
            response = await call_next(request)
            await self.events.after_response(request, response)
            return response

        configure_security(app)
        return app
