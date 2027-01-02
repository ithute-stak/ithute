from fastapi import FastAPI
from ithute_shared import ProductAccess, Verifier


def create_app(*, verify: Verifier | None = None, service=None) -> FastAPI:
    app = FastAPI(title="Customer Operations", openapi_url=None)
    access = ProductAccess("customer_operations", verify)
    access.install(app)
    if service is not None:
        from .api import install

        install(app, access, service)
    return app
