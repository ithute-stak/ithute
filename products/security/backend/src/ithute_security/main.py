from fastapi import FastAPI
from ithute_shared import ProductAccess, Verifier


def create_app(*, verify: Verifier | None = None) -> FastAPI:
    app = FastAPI(title="Security", openapi_url=None)
    ProductAccess("security", verify).install(app)
    return app
