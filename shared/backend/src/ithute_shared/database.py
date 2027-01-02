from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from .config import DatabaseSettings


class Database:
    """One engine per owner. No global registry, schema changes or implicit commits."""

    def __init__(self, settings: DatabaseSettings):
        self.engine = create_engine(settings.url, pool_pre_ping=True)
        self._sessions = sessionmaker(bind=self.engine, autoflush=False)

    def get_db(self) -> Iterator[Session]:
        with self._sessions() as session:
            yield session

    @contextmanager
    def transaction(self) -> Iterator[Session]:
        with self._sessions.begin() as session:
            yield session

    def close(self) -> None:
        self.engine.dispose()
