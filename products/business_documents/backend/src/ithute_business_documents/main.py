from fastapi import FastAPI
from ithute_shared import ProductAccess, Verifier


def create_app(*, verify: Verifier | None = None, service=None) -> FastAPI:
    app = FastAPI(title="Business Documents", openapi_url=None)
    access = ProductAccess("business_documents", verify)
    access.install(app)
    if service is not None:
        from .api import install

        install(app, access, service)
    return app
