"""Dedicated owner directory and document storage. Explicit first installation only."""

from uuid import UUID, uuid4

from sqlalchemy import MetaData, String, UniqueConstraint, Uuid
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.schema import CreateSchema

from ithute_document_engine import accounting, archive


class Base(DeclarativeBase):
    metadata = MetaData(schema="business_documents")


class Status:
    active = "active"


class Owner(Base):
    # The engine retains the historical table names in this private schema.
    __tablename__ = "mailboxes"
    __table_args__ = (UniqueConstraint("tenant_id", "subject"),)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid)
    subject: Mapped[str] = mapped_column(String(512))
    address: Mapped[str] = mapped_column(String(320), unique=True)
    status: Mapped[str] = mapped_column(String(16), default="inactive")


tables = archive.register_tables(Base.metadata)
entries = accounting.register_tables(Base.metadata)
# Disable owners instead of cascading a directory removal into financial history.
for table in Base.metadata.tables.values():
    for constraint in table.foreign_key_constraints:
        if constraint.referred_table is Owner.__table__:
            constraint.ondelete = "RESTRICT"


def initialize(engine):
    if engine.dialect.name != "postgresql":
        raise ValueError("Use a dedicated PostgreSQL database")
    with engine.begin() as conn:
        conn.execute(CreateSchema(Base.metadata.schema))
        Base.metadata.create_all(conn, checkfirst=False)
