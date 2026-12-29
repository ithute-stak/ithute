"""Additive, explicitly initialized tables in one product's login schema."""

from sqlalchemy import Column, Integer, JSON, MetaData, String, Table, inspect, text
from ..login.storage import check

metadata = MetaData(schema="product_login")


def key(name):
    return Column(name, String, primary_key=True)


def field(name, kind=String):
    return Column(name, kind, nullable=False)


events = Table(
    "security_events",
    metadata,
    Column("id", Integer, primary_key=True),
    field("tenant"),
    field("at", Integer),
    field("action"),
    field("actor"),
    field("target"),
    field("reference"),
)
factors = Table(
    "security_factors",
    metadata,
    key("account"),
    field("reference"),
    field("last_step", Integer),
    field("failures", Integer),
    field("retry", Integer),
)
members = Table(
    "security_members",
    metadata,
    key("account"),
    field("role"),
    field("permissions", JSON),
    field("version", Integer),
)
requests = Table(
    "security_requests",
    metadata,
    key("id"),
    field("tenant"),
    field("requester"),
    field("target"),
    field("role"),
    field("permissions", JSON),
    field("version", Integer),
    field("expires", Integer),
    field("status"),
)
devices = Table(
    "security_devices",
    metadata,
    key("id"),
    Column("fingerprint", String, unique=True, nullable=False),
    field("account"),
    field("issued", Integer),
    field("device"),
    field("method"),
    field("verified", Integer),
)


def schema(engine):
    return (engine.get_execution_options().get("schema_translate_map") or {}).get(
        metadata.schema, metadata.schema
    )


def enabled(engine):
    return inspect(engine).has_table(events.name, schema=schema(engine))


def initialize(engine, product):
    check(engine, product)
    if engine.dialect.name != "postgresql":
        raise ValueError("PostgreSQL required")
    name = engine.dialect.identifier_preparer.quote_schema(schema(engine))
    with engine.begin() as db:
        metadata.create_all(db, checkfirst=False)
        db.execute(
            text(f"""CREATE FUNCTION {name}.protect_events() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Security history is append only'; END $$""")
        )
        db.execute(
            text(f"""CREATE TRIGGER protect_events BEFORE UPDATE OR DELETE OR TRUNCATE
           ON {name}.security_events FOR EACH STATEMENT EXECUTE FUNCTION {name}.protect_events()""")
        )
