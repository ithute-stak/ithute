from fastapi import FastAPI
from ithute_shared import ProductAccess, Verifier


def create_app(*, verify: Verifier | None = None) -> FastAPI:
    app = FastAPI(title="Business Documents", openapi_url=None)
    ProductAccess("business_documents", verify).install(app)
    return app
