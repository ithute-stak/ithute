"""Read iMail configuration at factory invocation, never at module import."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, unquote, urlsplit


def _required(env, name):
    value = env.get(name, "")
    if not value.strip():
        raise RuntimeError(f"Missing {name}")
    return value


def _positive(env, name, default):
    raw = env.get(name, str(default))
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 10 or int(raw) < 1:
        raise ValueError(f"Invalid {name}")
    return int(raw)


@dataclass(frozen=True)
class HostedConfig:
    webmail_imap_host: str
    webmail_smtp_host: str
    redis_url: str = field(repr=False)
    key: str = field(repr=False)
    web_root: str | None = None
    webmail_imap_port: int = 993
    webmail_smtp_port: int = 587
    webmail_session_ttl_seconds: int = 86400
    webmail_login_window_seconds: int = 900
    webmail_login_max_attempts: int = 5
    webmail_login_lock_seconds: int = 900
    webmail_transport_timeout_seconds: int = 20

    def __post_init__(self):
        for protocol in ("imap", "smtp"):
            port = getattr(self, f"webmail_{protocol}_port")
            if not 1 <= port <= 65535:
                raise ValueError(f"Invalid IMAIL_{protocol.upper()}_PORT")
        if not self.redis_url.startswith(("redis://", "rediss://", "unix://")):
            raise ValueError("Invalid IMAIL_REDIS_URL")

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None):
        env = os.environ if env is None else env
        return cls(
            _required(env, "IMAIL_IMAP_HOST"),
            _required(env, "IMAIL_SMTP_HOST"),
            _required(env, "IMAIL_REDIS_URL"),
            _required(env, "IMAIL_SESSION_KEY"),
            env.get("IMAIL_WEB_ROOT"),
            _positive(env, "IMAIL_IMAP_PORT", 993),
            _positive(env, "IMAIL_SMTP_PORT", 587),
            _positive(env, "IMAIL_SESSION_TTL_SECONDS", 86400),
            _positive(env, "IMAIL_LOGIN_WINDOW_SECONDS", 900),
            _positive(env, "IMAIL_LOGIN_MAX_ATTEMPTS", 5),
            _positive(env, "IMAIL_LOGIN_LOCK_SECONDS", 900),
            _positive(env, "IMAIL_TRANSPORT_TIMEOUT_SECONDS", 20),
        )


def _database_name(url):
    try:
        parts = urlsplit(url)
        name = unquote(parts.path[1:])
        # Keep the path authoritative. A query parameter must not override
        # the database, endpoint or credentials given to the provider.
        options = parse_qsl(parts.query, keep_blank_values=True, strict_parsing=True)
        if (
            parts.scheme in {"postgresql", "postgresql+psycopg"}
            and parts.hostname
            and parts.port != 0
            and name.strip()
            and "/" not in name
            and not parts.fragment
            and all(
                key in {"sslmode", "sslrootcert", "connect_timeout", "application_name"}
                for key, _ in options
            )
        ):
            return name
    except ValueError:
        pass
    raise ValueError("Expected a PostgreSQL URL with an explicit database name")


@dataclass(frozen=True)
class ServiceConfig:
    """Dedicated provider configuration. Never use the platform DSN as a fallback."""

    mail: HostedConfig
    database_url: str = field(repr=False)

    def __post_init__(self):
        _database_name(self.database_url)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None):
        env = os.environ if env is None else env
        url = _required(env, "IMAIL_DATABASE_URL")
        name = _database_name(url)
        # Both of these are existing explicit deployment contracts. Apply the
        # same conservative database-name isolation rule to Accounting as to
        # the host platform, before constructing mail/DB/provider resources.
        # Do not scan arbitrary unrelated environment or read other stores.
        for setting in ("DATABASE_URL", "ACCOUNTING_DATABASE_URL"):
            other = env.get(setting)
            if other and _database_name(other) == name:
                raise ValueError("iMail requires a separate PostgreSQL database")
        return cls(HostedConfig.from_env(env), url)
