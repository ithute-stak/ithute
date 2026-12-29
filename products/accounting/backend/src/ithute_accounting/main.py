from fastapi import FastAPI

from .access.membership import Directory
from .api.directory import routes
from .configuration.settings import Settings, load
from .persistence.repository import DatabaseDirectory


def create_app(settings: Settings | None = None, *, login=None) -> FastAPI:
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

    if login is not None:
        login.install(app, "accounting")
    app.include_router(routes(directory, login))
    return app
