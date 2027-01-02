"""Opt-in typed settings for one deployment. No environment, network or DB side effects."""

from dataclasses import dataclass
import re
from collections.abc import Mapping


@dataclass(frozen=True, slots=True)
class ProductSettings:
    product: str
    session_seconds: int = 1800
    ticket_seconds: int = 900
    security: bool = False
    sso: bool = False
    organisations: bool = False
    account_tickets: bool = False
    # Historical implicit product-specific session file lookup remains the
    # default. A dedicated deployment may explicitly refuse that fallback.
    legacy_sessions_file: bool = True

    def __post_init__(self):
        if not isinstance(self.product, str) or not re.fullmatch(
            r"[a-z][a-z_]*", self.product
        ):
            raise ValueError("Invalid product")
        for seconds in (self.session_seconds, self.ticket_seconds):
            if type(seconds) is not int or not 60 <= seconds <= 3600:
                raise ValueError("Invalid lifetime")
        if not all(
            type(value) is bool
            for value in (
                self.security,
                self.sso,
                self.organisations,
                self.account_tickets,
                self.legacy_sessions_file,
            )
        ):
            raise ValueError("Invalid product switch")

    @classmethod
    def load(cls, product: str, values: Mapping[str, str]):
        defaults = cls(product)
        prefix = f"ITHUTE_{product.upper()}_PRODUCT_"
        options = {}
        for key, value in values.items():
            if not key.startswith(prefix):
                continue
            suffix = key[len(prefix) :]
            if not isinstance(value, str):
                raise ValueError("Expected a string setting")
            if suffix in {"SESSION_SECONDS", "TICKET_SECONDS"}:
                if not re.fullmatch(r"[0-9]{2,4}", value):
                    raise ValueError("Invalid lifetime")
                options[suffix.lower()] = int(value)
            elif suffix in {"SSO", "SECURITY", "ORGANISATIONS", "ACCOUNT_TICKETS", "LEGACY_SESSIONS_FILE"}:
                if value not in {"true", "false"}:
                    raise ValueError("Expected true or false")
                options[suffix.lower()] = value == "true"
            else:
                raise ValueError("Unknown product setting")
        return cls(product, **options) if options else defaults

    def login(
        self, engine, *, identity=None, security=None, organisations=None, legacy=None
    ):
        from .login import ProductLogin

        for required, provider in (
            (self.sso, identity),
            (self.security, security),
            (self.organisations, organisations),
        ):
            if required != (provider is not None):
                raise ValueError("Product configuration and providers disagree")
        return ProductLogin(
            self.product,
            engine,
            ttl=self.session_seconds,
            identity=identity,
            security=security,
            organisations=organisations,
            legacy=legacy,
            legacy_sessions_file=self.legacy_sessions_file,
        )

    def install_accounts(self, app, login):
        from .login.lifecycle import Lifecycle, tickets
        from .security.storage import schema
        from sqlalchemy import inspect

        if (
            login.product != self.product
            or login.ttl != self.session_seconds
            or getattr(login, "legacy_sessions_file", True) != self.legacy_sessions_file
            or self.security != (login.security is not None)
            or self.sso != (login.identity is not None)
            or self.organisations != (login.organisations is not None)
            or getattr(getattr(app.state, "access", None), "_verify", None) is not login
        ):
            raise ValueError("Mismatched product application")
        if not self.account_tickets:
            return None
        if not inspect(login.engine).has_table(
            tickets.name, schema=schema(login.engine)
        ):
            raise ValueError("Account tickets have not been provisioned")
        service = Lifecycle(login, lifetime=self.ticket_seconds)
        service.install(app)
        return service
