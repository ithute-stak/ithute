import os
import re
import tomllib
from pathlib import Path
from urllib.parse import unquote, urlsplit

from pydantic import Field, SecretStr

from ..access.membership import Member
from ..companies.model import Company, Contract


class Catalog(Contract):
    companies: tuple[Company, ...] = Field(min_length=1)

    def model_post_init(self, context):
        for attr in ("id", "slug"):
            if len({getattr(c, attr) for c in self.companies}) != len(self.companies):
                raise ValueError(f"Duplicate company {attr}")


class Access(Contract):
    members: tuple[Member, ...] = ()


class Settings(Contract):
    catalog: Catalog
    access: Access = Access()
    database_url: SecretStr | None = Field(default=None, repr=False, exclude=True)


def database(env):
    # No fallback to another product database.
    if "ACCOUNTING_DATABASE_URL" not in env:
        return None
    raw = env["ACCOUNTING_DATABASE_URL"]
    try:
        db = urlsplit(raw)
        name = db.path[1:]
        reserved = {"postgres", "template0", "template1"}
        for key, value in env.items():
            if (
                key != "ACCOUNTING_DATABASE_URL"
                and key.endswith("DATABASE_URL")
                and value
            ):
                reserved.add(unquote(urlsplit(value).path.lstrip("/")).casefold())
        if (
            db.scheme in {"postgresql", "postgresql+psycopg"}
            and db.hostname
            and db.port != 0
            and not db.query
            and not db.fragment
            and re.fullmatch("[a-zA-Z][a-zA-Z0-9_]{0,62}", name)
            and name.casefold() not in reserved
        ):
            return SecretStr(raw)
    except ValueError:
        pass
    raise ValueError("Expected a dedicated Accounting PostgreSQL URL")


def load(env=None) -> Settings:
    env = os.environ if env is None else env
    path = Path(
        env.get("ACCOUNTING_COMPANIES_FILE", Path(__file__).with_name("companies.toml"))
    )
    access = Access()
    if "ACCOUNTING_ACCESS_FILE" in env:
        access = Access.model_validate(
            tomllib.loads(Path(env["ACCOUNTING_ACCESS_FILE"]).read_text())
        )
    return Settings(
        catalog=Catalog.model_validate(tomllib.loads(path.read_text())),
        access=access,
        database_url=database(env),
    )
