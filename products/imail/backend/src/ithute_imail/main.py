"""iMail entry points. The provider-backed service never imports the Ithute app."""

import os
from collections.abc import Callable
from typing import TYPE_CHECKING

from fastapi import FastAPI

from .configuration import HostedConfig, ServiceConfig

if TYPE_CHECKING:
    from .composition import MailBackend


def standalone() -> FastAPI:
    """Strict Uvicorn factory for single-provider hosted mail."""
    from .standalone.runtime import build

    return build(HostedConfig.from_env())


def create_service(
    providers: Callable[[ServiceConfig], "MailBackend"],
    *,
    configure_security: Callable[[FastAPI], None],
    config: ServiceConfig | None = None,
) -> FastAPI:
    """Resolve a dedicated configuration before constructing any providers."""
    settings = config if config is not None else ServiceConfig.from_env()
    backend = providers(settings)
    return backend.create_app(configure_security=configure_security)


def create_app() -> FastAPI:
    """Compatibility factory for unconfigured package discovery."""
    if os.getenv("IMAIL_IMAP_HOST"):
        return standalone()
    return FastAPI(title="iMail", openapi_url=None)
