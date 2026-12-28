"""Public API for iMail."""

from .configuration import HostedConfig, ServiceConfig
from .main import create_app, create_service

__all__ = ["HostedConfig", "ServiceConfig", "create_app", "create_service"]
