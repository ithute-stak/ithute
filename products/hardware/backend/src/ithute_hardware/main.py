from fastapi import FastAPI
from ithute_shared import ProductAccess, Verifier


def create_app(*, verify: Verifier | None = None) -> FastAPI:
    app = FastAPI(title="Hardware", openapi_url=None)
    ProductAccess("hardware", verify).install(app)
    return app
