"""Only the dedicated Hardware database is provisioned here."""

from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import ForeignKey, MetaData, JSON, UniqueConstraint, DateTime, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.schema import CreateSchema


class Base(DeclarativeBase):
    metadata = MetaData(schema="hardware")


def initialize(engine):
    if engine.dialect.name != "postgresql":
        raise ValueError("Hardware requires PostgreSQL")
    with engine.begin() as conn:
        conn.execute(CreateSchema("hardware"))
        Base.metadata.create_all(conn, checkfirst=False)


class Account(Base):
    __tablename__ = "accounts"
    tenant_id: Mapped[UUID] = mapped_column(primary_key=True)


class Equipment(Base):
    __tablename__ = "equipment"
    __table_args__ = (
        UniqueConstraint("tenant_id", "tag"),
        UniqueConstraint("tenant_id", "server_id"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.tenant_id"))
    tag: Mapped[str]
    name: Mapped[str]
    server_id: Mapped[UUID]
    retired: Mapped[bool] = mapped_column(default=False)
    maintenance_until: Mapped[int | None]
    last_seen: Mapped[int | None]


class Reading(Base):
    __tablename__ = "readings"
    __table_args__ = (
        UniqueConstraint("equipment_id", "nonce"),
        UniqueConstraint("equipment_id", "issued"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    equipment_id: Mapped[UUID] = mapped_column(ForeignKey("equipment.id"))
    nonce: Mapped[str]
    issued: Mapped[int]
    payload: Mapped[dict] = mapped_column(JSON)
    health: Mapped[dict] = mapped_column(JSON)
    prediction: Mapped[dict] = mapped_column(JSON)


class Incident(Base):
    __tablename__ = "incidents"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    equipment_id: Mapped[UUID] = mapped_column(ForeignKey("equipment.id"), index=True)
    opened: Mapped[int]
    resolved: Mapped[int | None]
    acknowledged_by: Mapped[UUID | None]
    severity: Mapped[str]
    summary: Mapped[str]
    suppressed: Mapped[bool]


class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    equipment_id: Mapped[UUID] = mapped_column(ForeignKey("equipment.id"), index=True)
    actor: Mapped[UUID]
    action: Mapped[str]
    reference: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
