"""Dedicated Office version store. Provisioning is separate from application startup."""

from sqlalchemy import MetaData, create_engine, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from .routes import endpoints
from .store import VersionStore, register_versions


def engine_for(url):
    target = make_url(url)
    if (
        target.drivername not in {"postgresql", "postgresql+psycopg"}
        or not target.database
        or not target.host
        or set(target.query)
        - {"application_name", "sslmode", "sslrootcert", "connect_timeout"}
    ):
        raise ValueError("Expected a dedicated PostgreSQL database for Office")
    return create_engine(
        target.set(drivername="postgresql+psycopg"),
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"options": "-c search_path=public"},
    )


def initialize(url):
    engine = engine_for(url)
    try:
        with engine.begin() as db:
            if inspect(db).get_table_names():
                raise ValueError("Office initialization requires an empty database")
            register_versions(MetaData()).create(db)
    finally:
        engine.dispose()


class OfficeDatabase:
    def __init__(self, url, encrypt, decrypt):
        self.engine = engine_for(url)
        self.sessions = sessionmaker(self.engine)
        self.store = VersionStore(register_versions(MetaData()), encrypt, decrypt)

    def ready(self):
        with self.engine.connect() as db:
            tables = set(inspect(db).get_table_names())
            if tables & {
                "mailboxes",
                "tenants",
                "imail_schema_version",
                "imail_accounting",
            }:
                raise ValueError("Office must use a separate database")
            db.execute(select(self.store.versions).limit(0))

    def close(self):
        self.engine.dispose()

    def get_db(self):
        with self.sessions() as db:
            yield db

    def routes(self, prefix, identity):
        return endpoints(prefix, identity, get_db=self.get_db, store=self.store)
