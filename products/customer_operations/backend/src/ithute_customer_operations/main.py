from fastapi import FastAPI
from ithute_shared import ProductAccess, Verifier


def create_app(*, verify: Verifier | None = None) -> FastAPI:
    app = FastAPI(title="Customer Operations", openapi_url=None)
    ProductAccess("customer_operations", verify).install(app)
    return app
