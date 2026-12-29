"""Product-local identity records. No implicit provisioning or account discovery."""

from sqlalchemy import (
    Boolean,
    Column,
    ForeignKey,
    Integer,
    JSON,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    select,
)
from sqlalchemy.schema import CreateSchema

metadata = MetaData(schema="product_login")
deployment = Table("deployment", metadata, Column("product", String, primary_key=True))
accounts = Table(
    "accounts",
    metadata,
    Column("id", String, primary_key=True),
    Column("tenant", String, nullable=False),
    Column("subject", String, nullable=False),
    Column("username", String, nullable=False),
    Column("permissions", JSON, nullable=False),
    Column("active", Boolean, nullable=False),
    Column("salt", String),
    Column("digest", String),
    Column("issuer", String),
    Column("external_id", String),
    Column("failures", Integer, nullable=False, default=0),
    Column("retry", Integer, nullable=False, default=0),
    UniqueConstraint("tenant", "subject"),
    UniqueConstraint("tenant", "username"),
    UniqueConstraint("tenant", "issuer", "external_id"),
)
sessions = Table(
    "sessions",
    metadata,
    Column("fingerprint", String, primary_key=True),
    Column("account", ForeignKey(accounts.c.id), nullable=False, index=True),
    Column("pending_until", Integer),
    Column("expires", Integer, nullable=False, index=True),
    Column("issuer", String),
    Column("external_id", String),
)
flows = Table(
    "flows",
    metadata,
    Column("state", String, primary_key=True),
    Column("binding", String, nullable=False),
    Column("tenant", String, nullable=False),
    Column("nonce", String, nullable=False),
    Column("verifier", String, nullable=False),
    Column("expires", Integer, nullable=False, index=True),
    Column("issuer", String, nullable=False),
    Column("client", String, nullable=False),
)


def initialize(engine, product):
    if engine.dialect.name != "postgresql":
        raise ValueError("PostgreSQL required")
    with engine.begin() as db:
        db.execute(CreateSchema(metadata.schema))
        metadata.create_all(db, checkfirst=False)
        db.execute(deployment.insert().values(product=product))


def check(engine, product):
    with engine.connect() as db:
        if db.execute(select(deployment.c.product)).scalar_one() != product:
            raise ValueError("Wrong product database")
