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
        from .cloud.configured_storage import open_storage

        return open_storage(self.database_url, encrypt, decrypt)
