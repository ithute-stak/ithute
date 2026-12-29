"""Independent metadata. Never store raw keys, tokens or webhook secrets."""

from uuid import UUID, uuid4
from datetime import datetime
from sqlalchemy import (
    MetaData,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    ForeignKeyConstraint,
    JSON,
    func,
)
from sqlalchemy.schema import CreateSchema
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(schema="developer")


def initialize(engine):
    if engine.dialect.name != "postgresql":
        raise ValueError("PostgreSQL required")
    with engine.begin() as conn:
        conn.execute(CreateSchema("developer"))
        Base.metadata.create_all(conn, checkfirst=False)


class Account(Base):
    __tablename__ = "accounts"
    tenant_id: Mapped[UUID] = mapped_column(primary_key=True)


class Record:
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.tenant_id"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Resource(Record):
    owner_user_id: Mapped[UUID] = mapped_column(index=True)
    product: Mapped[str]


class Request(Resource, Base):
    __tablename__ = "access_requests"
    justification: Mapped[str]
    status: Mapped[str] = mapped_column(default="pending")
    reviewer: Mapped[UUID | None]
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ApiKey(Resource, Base):
    __tablename__ = "api_keys"
    name: Mapped[str]
    prefix: Mapped[str]
    key_hash: Mapped[str] = mapped_column(unique=True)
    scopes: Mapped[str]
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Client(Resource, Base):
    __tablename__ = "clients"
    __table_args__ = (
        UniqueConstraint("tenant_id", "client_id"),
        UniqueConstraint("tenant_id", "owner_user_id", "product", "id"),
    )
    client_id: Mapped[str]
    name: Mapped[str]
    scopes: Mapped[list[str]] = mapped_column(JSON)
    active: Mapped[bool] = mapped_column(default=True)


class Subscription(Resource, Base):
    __tablename__ = "webhooks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "owner_user_id", "product", "client"],
            [
                "clients.tenant_id",
                "clients.owner_user_id",
                "clients.product",
                "clients.id",
            ],
        ),
        UniqueConstraint("client", "event", "target"),
    )
    client: Mapped[UUID]
    event: Mapped[str]
    target: Mapped[str]
    reference_id: Mapped[UUID]
    active: Mapped[bool] = mapped_column(default=False)


class AuditLog(Record, Base):
    __tablename__ = "audit"
    actor_user_id: Mapped[UUID]
    action: Mapped[str]
    resource_type: Mapped[str]
    resource_id: Mapped[str]
