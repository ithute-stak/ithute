from logging import Logger
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .errors import AccessDenied


def install_api(app: FastAPI, logger: Logger) -> None:
    """Opt in once on a new app, before startup. Leave host logging untouched."""

    @app.exception_handler(AccessDenied)
    async def access_error(request: Request, exc: AccessDenied):
        status, detail = exc.error.value
        return JSONResponse(
            status_code=status,
            content={
                "detail": detail,
                "code": exc.error.name.lower(),
                "request_id": request.state.request_id,
            },
        )

    @app.middleware("http")
    async def correlate(request: Request, call_next):
        request_id = uuid4().hex
        request.state.request_id = request_id
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            logger.info(
                "http.request", extra={"request_id": request_id, "status_code": status}
            )
