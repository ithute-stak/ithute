from fastapi import FastAPI

from ithute_shared import ProductAccess, Verifier
from ithute_shared.login.lifecycle import Lifecycle


def create_app(
    *, verify: Verifier | None = None, lifecycle: Lifecycle | None = None
) -> FastAPI:
    """Opt in to account redemption using this product's own trusted lifecycle.

    Ticket issuance remains an explicit trusted operator action. Neither the
    default app nor an unauthenticated browser can issue or grant accounts.
    """
    if lifecycle is not None and (
        not isinstance(lifecycle, Lifecycle)
        or lifecycle.login is not verify
        or lifecycle.login.product != "identity"
    ):
        raise ValueError("Identity lifecycle must use this product's verifier")
    app = FastAPI(title="Identity", openapi_url=None)
    ProductAccess("identity", verify, review_other_sessions=True).install(app)
    if lifecycle is not None:
        lifecycle.install(app)
    return app
