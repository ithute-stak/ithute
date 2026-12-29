from fastapi import FastAPI
from ithute_shared import ProductAccess, Verifier


def create_app(*, verify: Verifier | None = None) -> FastAPI:
    app = FastAPI(title="Identity", openapi_url=None)
    ProductAccess("identity", verify, review_other_sessions=True).install(app)
    return app
