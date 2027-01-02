"""Product-owned state only. No remote credentials, command execution or backup contents."""

from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import MetaData, DateTime, ForeignKey, JSON, UniqueConstraint, func
from sqlalchemy.schema import CreateSchema
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(schema="operations")


def initialize(engine):
    if engine.dialect.name != "postgresql":
        raise ValueError("PostgreSQL required")
    with engine.begin() as conn:
        conn.execute(CreateSchema("operations"))
        Base.metadata.create_all(conn, checkfirst=False)


class Account(Base):
    __tablename__ = "accounts"
    tenant_id: Mapped[UUID] = mapped_column(primary_key=True)


class Server(Base):
    __tablename__ = "servers"
    __table_args__ = (UniqueConstraint("tenant_id", "hostname"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.tenant_id"), index=True
    )
    name: Mapped[str]
    hostname: Mapped[str]
    public_ip: Mapped[str | None]
    provider: Mapped[str | None]
    region: Mapped[str]
    roles_json: Mapped[str]
    notes: Mapped[str | None]
    status: Mapped[str] = mapped_column(default="active")
    cpu_alert_percent: Mapped[int] = mapped_column(default=90)
    memory_alert_percent: Mapped[int] = mapped_column(default=90)
    disk_alert_percent: Mapped[int] = mapped_column(default=85)
    offline_alert_minutes: Mapped[int] = mapped_column(default=5)


class Sample(Base):
    __tablename__ = "samples"
    server_id: Mapped[UUID] = mapped_column(ForeignKey("servers.id"), primary_key=True)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), primary_key=True
    )
    evidence: Mapped[dict] = mapped_column(JSON)


class Incident(Base):
    __tablename__ = "incidents"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    server_id: Mapped[UUID] = mapped_column(ForeignKey("servers.id"), index=True)
    code: Mapped[str]
    severity: Mapped[str]
    message: Mapped[str]
    status: Mapped[str] = mapped_column(default="open")
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Review(Base):
    __tablename__ = "reviews"
    server_id: Mapped[UUID] = mapped_column(ForeignKey("servers.id"), primary_key=True)
    request_id: Mapped[UUID] = mapped_column(primary_key=True)
    kind: Mapped[str]
    payload: Mapped[dict] = mapped_column(JSON)
    actor: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    server_id: Mapped[UUID] = mapped_column(ForeignKey("servers.id"), index=True)
    actor: Mapped[UUID]
    action: Mapped[str]
    reference: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
