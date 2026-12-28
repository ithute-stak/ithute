from fastapi import FastAPI
from ithute_shared import ProductAccess, Verifier


def create_app(*, verify: Verifier | None = None) -> FastAPI:
    app = FastAPI(title="Hosting", openapi_url=None)
    ProductAccess("hosting", verify).install(app)
    return app
