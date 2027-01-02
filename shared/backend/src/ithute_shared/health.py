"""Private product health application. Mount only on a management listener."""

from time import time

from fastapi import FastAPI, Response
from sqlalchemy import select


def database(engine, owner, *required):
    """Check ownership and the ability to read all expected columns, without fetching rows."""

    def check(product):
        with engine.connect() as db:
            if db.execute(select(owner.c.product)).scalar_one() != product:
                return False
            for table in required:
                db.execute(select(table).limit(0)).close()
            return True

    return check


def worker_health(engine, *, max_delay, clock=time):
    """A failed event or late claim needs attention, not a product outage."""
    from .workers import owner, jobs

    if type(max_delay) is not int or max_delay < 0:
        raise ValueError("Invalid delay")

    def check(product):
        with engine.connect() as db:
            if db.execute(select(owner.c.product)).scalar_one() != product:
                return False
            late = jobs.c.state.in_(("queued", "running")) & (
                jobs.c.due < int(clock()) - max_delay
            )
            return (
                db.scalar(
                    select(jobs.c.identifier)
                    .where((jobs.c.state == "failed") | late)
                    .limit(1)
                )
                is None
            )

    return check


def management(product, *, required, optional=()):
    required, optional = tuple(required), tuple(optional)
    if (
        not product
        or not required
        or not all(callable(probe) for probe in required + optional)
    ):
        raise ValueError("Configure local readiness checks")
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    headers = {"Cache-Control": "no-store"}

    def healthy(probes):
        try:
            return all(check(product) is True for check in probes)
        except Exception:
            return False

    @app.get("/live")
    def live():
        return Response(status_code=204, headers=headers)

    @app.get("/ready")
    def ready():
        return Response(status_code=204 if healthy(required) else 503, headers=headers)

    @app.get("/metrics")
    def metrics():
        output = (
            f"ithute_product_ready {int(healthy(required))}\n"
            f"ithute_optional_degraded {int(not healthy(optional))}\n"
        )
        return Response(output, media_type="text/plain", headers=headers)

    return app
