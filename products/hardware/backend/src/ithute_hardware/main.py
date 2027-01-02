from fastapi import FastAPI
from ithute_shared import ProductAccess, Verifier


def create_app(*, verify: Verifier | None = None, service=None, maintenance_receipts: bool = False) -> FastAPI:
    if maintenance_receipts and service is None:
        raise ValueError("Maintenance receipts require the Hardware service")
    app = FastAPI(title="Hardware", openapi_url=None)
    access = ProductAccess("hardware", verify)
    access.install(app)
    if service is not None:
        from .api import install

        install(app, access, service, maintenance_receipts=maintenance_receipts)
    return app
