from fastapi import FastAPI

from .access.membership import Directory
from .api.directory import routes
from .configuration.settings import Settings, load
from .persistence.repository import DatabaseDirectory


def create_app(settings: Settings | None = None, *, login=None, manual_journals: bool = False, account_lifecycle=None) -> FastAPI:
    if type(manual_journals) is not bool:
        raise ValueError("Manual journal flag must be an explicit boolean")
    # Optional operator-supplied adapter, just like the existing login
    # dependency. Accounting never imports a sibling product or creates
    # accounts/tickets on startup. The same authority must serve both.
    if account_lifecycle is not None and (
        login is None or getattr(login, "product", None) != "accounting"
        or getattr(account_lifecycle, "login", None) is not login
        or getattr(account_lifecycle, "withdrawal", None) is not None
        or not callable(getattr(account_lifecycle, "install", None))
    ):
        raise ValueError("Account lifecycle must use Accounting's configured local login")
    config = settings or load()
    directory = Directory(config.catalog.companies, config.access.members)
    if config.database_url is not None:
        directory = DatabaseDirectory(config.database_url, directory)
    app = FastAPI(
        title="Ithute Accounting",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.middleware("http")
    async def private(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    if manual_journals and (login is None or not isinstance(directory, DatabaseDirectory)):
        raise ValueError("Manual journals require local login and a dedicated Accounting database")
    if login is not None:
        access = login.install(app, "accounting")
        if account_lifecycle is not None:
            account_lifecycle.install(app)
        if manual_journals:
            from .api.manual_journals import routes as manual_routes

            app.include_router(manual_routes(directory, access))
    app.include_router(routes(directory, login))
    return app
