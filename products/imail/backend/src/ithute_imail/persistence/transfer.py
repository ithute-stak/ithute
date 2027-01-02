"""Offline, one-shot import. No application startup or implicit data movement."""

from hashlib import sha256

from sqlalchemy import inspect

from ..configuration import _database_name
from .database import engine_for
from .models import metadata


def _export(cursor, query, sink=None):
    digest = sha256()
    with cursor.copy(f"COPY ({query}) TO STDOUT") as rows:
        for row in rows:
            digest.update(row)
            if sink is not None:
                sink.write(row)
    return cursor.rowcount, digest.digest()


def _transfer(source, target):
    source.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    for connection in (source, target):
        connection.exec_driver_sql("SET LOCAL TIME ZONE 'UTC'")
        connection.exec_driver_sql("SET LOCAL DateStyle = 'ISO, YMD'")
        connection.exec_driver_sql("SET LOCAL row_security = off")
    target.exec_driver_sql("SELECT pg_advisory_xact_lock(193624, 20)")
    if (
        target.exec_driver_sql(
            "SELECT version_num FROM imail_schema_version"
        ).scalar_one()
        != "imail_0001"
    ):
        raise RuntimeError("Unexpected iMail revision")
    tables = metadata.sorted_tables
    target.exec_driver_sql(
        "LOCK TABLE " + ", ".join(t.name for t in tables) + " IN ACCESS EXCLUSIVE MODE"
    )
    origin = inspect(source)
    for table in tables:
        if target.exec_driver_sql(
            f"SELECT EXISTS (SELECT FROM {table.name})"
        ).scalar_one():
            raise RuntimeError("Destination must be empty")
        if {c["name"] for c in origin.get_columns(table.name, schema="public")} != set(
            table.c.keys()
        ):
            raise RuntimeError(f"Source columns differ for {table.name}")

    counts = {}
    # Names come only from product metadata. Text COPY preserves nulls,
    # encrypted payloads and UUIDs without deserializing customer documents.
    with (
        source.connection.driver_connection.cursor() as src,
        target.connection.driver_connection.cursor() as dst,
    ):
        for table in tables:
            columns = ", ".join(table.c.keys())
            order = ", ".join(table.primary_key.columns.keys())
            query = f"SELECT {columns} FROM public.{table.name} ORDER BY {order}"
            with dst.copy(f"COPY public.{table.name} ({columns}) FROM STDIN") as sink:
                expected = _export(src, query, sink)
            if expected != _export(dst, query):
                raise RuntimeError(f"Verification failed for {table.name}")
            counts[table.name] = expected[0]
    target.exec_driver_sql("SET CONSTRAINTS ALL IMMEDIATE")
    return counts


def copy_snapshot(source_url, destination_url):
    """Copy a consistent read-only snapshot to an empty, offline iMail database."""
    if _database_name(source_url) == _database_name(destination_url):
        raise ValueError("Source and destination databases must differ")
    source = engine_for(source_url)
    target = engine_for(destination_url)
    try:
        with target.begin() as destination, source.begin() as origin:
            return _transfer(origin, destination)
    finally:
        source.dispose()
        target.dispose()
