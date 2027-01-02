"""Standalone regression. Only synthetic data in freshly created loopback databases."""

import os
import subprocess
from uuid import uuid4
from importlib import import_module
from pathlib import Path
import sys

from sqlalchemy import Column, Integer, MetaData, Table, create_engine, select
from sqlalchemy.schema import CreateSchema
from ithute_shared.business_store import BusinessStore
from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parents[2]
paths = sorted((ROOT / "products").glob("*/backend/src"))
sys.path[:0] = [str(path) for path in paths]


def models():
    for path in paths:
        product = path.parents[1].name
        if product in {"accounting", "imail", "identity", "security"}:
            continue
        if product == "office":
            from ithute_office.cloud.store import register_versions

            data = MetaData()
            register_versions(data)
        else:
            module = "models" if product == "billing" else "storage"
            data = import_module(f"ithute_{product}.{module}").Base.metadata
        yield product, data


def exercise(product, data):
    database = "test_" + uuid4().hex
    port = int(os.environ["PGPORT"])
    subprocess.run(
        ["createdb", "-h", "127.0.0.1", "-p", str(port), database], check=True
    )
    engine = create_engine(
        URL.create("postgresql+psycopg", host="127.0.0.1", port=port, database=database)
    )
    marker = Table(
        "fixture_change",
        MetaData(schema=data.schema),
        Column("id", Integer, primary_key=True, autoincrement=False),
    )
    store = BusinessStore(product, database, data, [("fixture", marker)])
    try:
        with engine.begin() as db:
            if data.schema:
                db.execute(CreateSchema(data.schema))
            data.create_all(db, checkfirst=False)
        with engine.connect() as db:
            with db.begin() as trial:
                assert store.apply(db) == ("baseline", "fixture")
                trial.rollback()
            with db.begin():
                assert store.plan(db) == ("baseline", "fixture")
                assert store.apply(db) == ("baseline", "fixture")
                db.execute(marker.insert().values(id=1))
            with db.begin():
                assert store.apply(db) == ()
                assert db.scalar(select(marker.c.id)) == 1
                for wrong in [
                    BusinessStore(product, "different_database", data),
                    BusinessStore(product, database, data, [("changed", marker)]),
                ]:
                    try:
                        wrong.apply(db)
                    except ValueError:
                        pass
                    else:
                        raise AssertionError("Incorrect ownership or history accepted")
        print(product, len(data.tables), "tables checked")
    finally:
        engine.dispose()


if __name__ == "__main__":
    if os.environ.get("ITHUTE_DISPOSABLE_POSTGRES") != "1":
        raise SystemExit("Requires a disposable loopback PostgreSQL cluster")
    checked = list(models())
    assert len(checked) == 10
    for product, data in checked:
        exercise(product, data)
