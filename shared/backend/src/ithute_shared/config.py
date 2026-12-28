from collections.abc import Mapping
from dataclasses import dataclass, field

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


@dataclass(frozen=True, slots=True)
class DatabaseSettings:
    url: str = field(repr=False)

    @classmethod
    def load(cls, values: Mapping[str, str]) -> "DatabaseSettings":
        return cls(values.get("DATABASE_URL", "").strip())

    def __post_init__(self):
        try:
            make_url(self.url)
        except (ArgumentError, ValueError):
            raise ValueError("Missing or invalid DATABASE_URL") from None
