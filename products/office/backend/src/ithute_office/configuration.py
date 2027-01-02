"""Opt-in, product-owned Office storage composition; no provision on startup."""

from collections.abc import Mapping
from dataclasses import dataclass, field
import re
from urllib.parse import parse_qsl, unquote, urlsplit

_OPTIONS = {"application_name", "sslmode", "sslrootcert", "connect_timeout"}
_OTHER_STORES = ("DATABASE_URL", "IMAIL_DATABASE_URL", "ACCOUNTING_DATABASE_URL",
                 "OFFICE_LOGIN_DATABASE_URL")


def _database_name(url):
    """Conservative name identity, without connecting or exposing the URI."""
    if isinstance(url, str) and url and not any(c.isspace() for c in url):
        try:
            parts = urlsplit(url)
            name = unquote(parts.path[1:])
            options = parse_qsl(parts.query, keep_blank_values=True, strict_parsing=True)
            names = [key for key, _ in options]
            if (parts.scheme in {"postgresql", "postgresql+psycopg"}
                    and parts.hostname and parts.port != 0 and not parts.fragment
                    and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", name)
                    and name.casefold() not in {"postgres", "template0", "template1"}
                    and set(names) <= _OPTIONS and len(names) == len(set(names))):
                return name.casefold()
        except (TypeError, ValueError):
            pass
    raise ValueError("Expected explicit dedicated Office PostgreSQL configuration")


@dataclass(frozen=True)
class OfficeStorageSettings:
    """Separate storage URL, with no host fallback or implicit encryption key."""
    database_url: str = field(repr=False)

    def __post_init__(self):
        _database_name(self.database_url)

    @classmethod
    def from_mapping(cls, values: Mapping[str, str]):
        url = values.get("OFFICE_DATABASE_URL")
        name = _database_name(url)
        # Compare only known, explicitly supplied deployment contracts.
        # Equal names are refused even if the host labels or roles differ.
        for setting in _OTHER_STORES:
            other = values.get(setting)
            if other and _database_name(other) == name:
                raise ValueError("Office requires separate product databases")
        return cls(url)

    def open(self, *, encrypt, decrypt):
        """Open a provisioned V1/V2 Office-only store; never create tables."""
        if not callable(encrypt) or not callable(decrypt):
            raise ValueError("Explicit Office encryption functions required")
        from sqlalchemy import inspect
        from .cloud.database import OfficeDatabase
        from .cloud.schema_versions import HISTORY_SCHEMA

        storage = OfficeDatabase(self.database_url, encrypt, decrypt)
        try:
            with storage.engine.connect() as db:
                inspector = inspect(db)
                schemas = {s for s in inspector.get_schema_names()
                           if not s.startswith("pg_") and s != "information_schema"}
                if (schemas - {"public", HISTORY_SCHEMA}
                        or set(inspector.get_table_names(schema="public")) != {"imail_office_versions"}
                        or inspector.get_view_names(schema="public")
                        or inspector.get_materialized_view_names(schema="public")):
                    raise ValueError("Office requires an existing Office-only storage schema")
                if HISTORY_SCHEMA in schemas and (
                        set(inspector.get_table_names(schema=HISTORY_SCHEMA)) != {"native_schema_history_v1"}
                        or inspector.get_view_names(schema=HISTORY_SCHEMA)
                        or inspector.get_materialized_view_names(schema=HISTORY_SCHEMA)):
                    raise ValueError("Office requires its reviewed storage history schema")
            storage.ready()
            return storage
        except BaseException:
            storage.close()
            raise
