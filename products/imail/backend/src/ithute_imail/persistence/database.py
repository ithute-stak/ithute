"""Explicit, separately pooled PostgreSQL connections for the dedicated service."""

from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from ..configuration import ServiceConfig, _database_name


def engine_for(url: str):
    _database_name(url)
    return create_engine(
        make_url(url).set(drivername="postgresql+psycopg"),
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"options": "-c search_path=public"},
    )


def _check_database(connection, _record):
    """Check each new physical connection before a provider can issue queries."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT to_regclass('public.imail_schema_version') IS NOT NULL
                   AND to_regclass('public.alembic_version') IS NULL
                   AND to_regclass('public.tenants') IS NULL
            """)
            if not cursor.fetchone()[0]:
                raise RuntimeError("Expected a migrated, dedicated iMail database")
            cursor.execute("SELECT version_num FROM public.imail_schema_version")
            if cursor.fetchall() != [("imail_0001",)]:
                raise RuntimeError("Unexpected iMail revision")
    finally:
        connection.rollback()


class MailDatabase:
    def __init__(self, config: ServiceConfig):
        self.engine = engine_for(config.database_url)
        event.listen(self.engine, "connect", _check_database)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)

    def close(self):
        self.engine.dispose()

    def get_db(self):
        """Request dependency for existing handlers that manage their own commits."""
        with self.sessions() as session:
            yield session

    @contextmanager
    def mailbox(self, tenant_id, mailbox_id, *, account_id=None):
        from .repositories import MailboxRepository

        with self.sessions.begin() as session:
            yield MailboxRepository(session, tenant_id, mailbox_id, account_id)
