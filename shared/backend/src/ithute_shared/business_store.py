"""Explicit, additive PostgreSQL changes for one dedicated product store.

A caller supplies the baseline metadata and ordered new tables from the owning
package. This module never opens connections, alters rows or commits transactions.
"""

from hashlib import sha256
import re

from sqlalchemy import Column, Integer, MetaData, String, Table, inspect, select, text
from sqlalchemy.schema import CreateIndex, CreateTable, UniqueConstraint


def _digest(tables, dialect):
    parts = []
    for table in sorted(tables, key=lambda t: t.name):
        parts.append(str(CreateTable(table).compile(dialect=dialect)))
        parts.extend(
            sorted(str(CreateIndex(i).compile(dialect=dialect)) for i in table.indexes)
        )
        for col in table.columns:
            if hasattr(col.type, "enums"):
                parts.append(repr(col.type.enums))
    return sha256("\n".join(parts).encode()).hexdigest()


def _verify(inspector, schema, table):
    actual = {c["name"]: c for c in inspector.get_columns(table.name, schema=schema)}
    if set(actual) != set(table.columns.keys()):
        raise ValueError(f"Column drift in {table.name}")
    for col in table.columns:
        value = actual[col.name]
        if (
            value["nullable"] != col.nullable
            or value["type"].compile(dialect=inspector.bind.dialect)
            != col.type.compile(dialect=inspector.bind.dialect)
            or getattr(value["type"], "enums", None) != getattr(col.type, "enums", None)
        ):
            raise ValueError(f"Column drift in {table.name}.{col.name}")
    pk = inspector.get_pk_constraint(table.name, schema=schema)
    if pk["constrained_columns"] != list(table.primary_key.columns.keys()):
        raise ValueError(f"Key drift in {table.name}")
    unique = {
        tuple(key["column_names"])
        for key in inspector.get_unique_constraints(table.name, schema=schema)
    }
    expected = {
        tuple(key.columns.keys())
        for key in table.constraints
        if isinstance(key, UniqueConstraint)
    }
    if unique != expected:
        raise ValueError(f"Unique constraint drift in {table.name}")
    links = set()
    for key in inspector.get_foreign_keys(table.name, schema=schema):
        if key["referred_schema"] not in {schema, None}:
            raise ValueError("Cross-schema reference")
        links.add(
            (
                tuple(key["constrained_columns"]),
                key["referred_table"],
                tuple(key["referred_columns"]),
            )
        )
    if links != {
        (
            tuple(fk.column_keys),
            fk.referred_table.name,
            tuple(e.column.name for e in fk.elements),
        )
        for fk in table.foreign_key_constraints
    }:
        raise ValueError(f"Foreign key drift in {table.name}")


class BusinessStore:
    """One stable baseline plus an ordered sequence of explicitly named additions."""

    def __init__(self, product, database, baseline, additions=()):
        if not re.fullmatch(r"[a-z][a-z_]*", product) or not database:
            raise ValueError("Product and database required")
        self.schema = product if product != "office" else "public"
        self.product = product
        self.database = database
        self.steps = [("baseline", tuple(baseline.tables.values()))] + [
            (revision, (table,)) for revision, table in additions
        ]
        if not self.steps[0][1]:
            raise ValueError("Empty baseline")
        self.ledger = Table(
            "ithute_store_history",
            MetaData(schema=self.schema),
            Column("position", Integer, primary_key=True, autoincrement=False),
            Column("product", String, nullable=False),
            Column("revision", String, nullable=False),
            Column("digest", String, nullable=False),
        )
        names = {self.ledger.name}
        revisions = set()
        for revision, tables in self.steps:
            if not revision or revision in revisions:
                raise ValueError("Duplicate or missing revision")
            revisions.add(revision)
            for table in tables:
                if (table.schema or "public") != self.schema or table.name in names:
                    raise ValueError("Unexpected table owner or duplicate table")
                if any(
                    (fk.column.table.schema or "public") != self.schema
                    for fk in table.foreign_keys
                ):
                    raise ValueError("Cross-schema reference")
                names.add(table.name)

    def _target(self, db):
        if db.dialect.name != "postgresql" or db.get_execution_options().get(
            "schema_translate_map"
        ):
            raise ValueError("Dedicated PostgreSQL database required")
        if db.scalar(text("select current_database()")) != self.database:
            raise ValueError("Wrong database")
        inspector = inspect(db)
        if "product_login" in inspector.get_schema_names():
            from .login.storage import deployment

            if db.execute(select(deployment.c.product)).scalar_one() != self.product:
                raise ValueError("Different login owner")
        for namespace in inspector.get_schema_names():
            if namespace not in {
                self.schema,
                "product_login",
                "information_schema",
            } and not namespace.startswith("pg_"):
                if inspector.get_table_names(schema=namespace):
                    raise ValueError("Unexpected business schema")

    def _expected(self, db):
        return [
            (i, self.product, revision, _digest(tables, db.dialect))
            for i, (revision, tables) in enumerate(self.steps)
        ]

    def plan(self, db):
        self._target(db)
        inspector = inspect(db)
        found = set(inspector.get_table_names(schema=self.schema))
        previous = []
        if self.ledger.name in found:
            _verify(inspector, self.schema, self.ledger)
            previous = list(
                db.execute(select(self.ledger).order_by(self.ledger.c.position))
            )
            if not previous or previous != self._expected(db)[: len(previous)]:
                raise ValueError(
                    "History does not match this product and revision chain"
                )
            found.remove(self.ledger.name)
        expected = [
            t for _, tables in self.steps[: max(len(previous), 1)] for t in tables
        ]
        if found != {t.name for t in expected}:
            raise ValueError("Missing or unexpected business tables")
        for table in expected:
            _verify(inspector, self.schema, table)
        return tuple(step[0] for step in self.steps[len(previous) :])

    def apply(self, db):
        if (
            db.dialect.name != "postgresql"
            or not db.in_transaction()
            or getattr(db.connection.driver_connection, "autocommit", False)
        ):
            raise ValueError("Explicit PostgreSQL transaction required")
        self._target(db)
        db.execute(
            text(
                "select pg_advisory_xact_lock(hashtext(current_database()),hashtext(:name))"
            ),
            {"name": self.ledger.name},
        )
        pending = self.plan(db)
        rows = self._expected(db)
        for position in range(len(rows) - len(pending), len(rows)):
            if position == 0:
                self.ledger.create(db, checkfirst=False)
            else:
                self.steps[position][1][0].create(db, checkfirst=False)
            db.execute(
                self.ledger.insert().values(
                    dict(zip(self.ledger.columns.keys(), rows[position], strict=True))
                )
            )
        if self.plan(db):
            raise ValueError("Incomplete revision chain")
        return pending
