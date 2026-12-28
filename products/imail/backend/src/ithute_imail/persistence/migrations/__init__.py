"""Run the product's packaged Alembic history outside application startup."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from ..database import engine_for


def migrate(database_url, *, rollback_empty=False):
    engine = engine_for(database_url)
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("SELECT pg_advisory_xact_lock(193624, 20)")
            tables = set(inspect(connection).get_table_names(schema="public"))
            if "alembic_version" in tables or "tenants" in tables:
                raise RuntimeError("Refusing to migrate a platform database")
            if "imail_schema_version" not in tables and (tables or rollback_empty):
                raise RuntimeError("Expected an empty dedicated iMail database")
            config = Config()
            config.set_main_option(
                "script_location", str(Path(__file__).parent).replace("%", "%%")
            )
            config.attributes["connection"] = connection
            if rollback_empty:
                command.downgrade(config, "base")
            else:
                command.upgrade(config, "head")
    finally:
        engine.dispose()
