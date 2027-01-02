"""Office-only database validation in the permitted cloud persistence boundary."""

from sqlalchemy import inspect

from .database import OfficeDatabase
from .schema_versions import HISTORY_SCHEMA


def open_storage(url, encrypt, decrypt):
    """Open an existing dedicated V1/V2 store without initializing it."""
    storage = OfficeDatabase(url, encrypt, decrypt)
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
