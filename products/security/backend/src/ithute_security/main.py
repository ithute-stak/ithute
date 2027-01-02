from fastapi import FastAPI
from ithute_shared import ProductAccess, Verifier
from .overview import Monitor, install_monitor


def create_app(
    *, verify: Verifier | None = None, monitor: Monitor | None = None, oversight=None
) -> FastAPI:
    app = FastAPI(title="Security", openapi_url=None)
    access = ProductAccess("security", verify)
    access.install(app)
    if monitor is not None:
        install_monitor(app, access, monitor)
    if oversight is not None:
        from .oversight import install

        install(app, access, oversight)
    return app
