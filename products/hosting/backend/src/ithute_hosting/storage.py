import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKeyConstraint,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import Uuid as UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.schema import CreateSchema


class Base(DeclarativeBase):
    metadata = MetaData(schema="hosting")


HOSTING_RULES_VERSION = "2026-09-13"


class HostingProject(Base):
    __tablename__ = "hosting_projects"
    __table_args__ = (
        UniqueConstraint("tenant_id", "slug", name="uq_hosting_project_tenant_slug"),
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("hostname", name="uq_hosting_project_hostname"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    node_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True, index=True
    )
    domain_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), nullable=False)
    hostname: Mapped[str | None] = mapped_column(String(253), nullable=True)
    runtime: Mapped[str] = mapped_column(String(32), nullable=False)
    source_repository: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    source_branch: Mapped[str] = mapped_column(
        String(160), default="main", nullable=False
    )
    build_command: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    start_command: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    image_ref: Mapped[str | None] = mapped_column(String(500), nullable=True)
    container_port: Mapped[int] = mapped_column(Integer, default=8080, nullable=False)
    health_path: Mapped[str] = mapped_column(String(500), default="/", nullable=False)
    storage_mb: Mapped[int] = mapped_column(Integer, nullable=False)
    memory_mb: Mapped[int] = mapped_column(Integer, nullable=False)
    cpu_millicores: Mapped[int] = mapped_column(Integer, nullable=False)
    pid_limit: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default="configured", nullable=False, index=True
    )
    failover_policy: Mapped[str] = mapped_column(
        String(32), default="manual", nullable=False, index=True
    )
    rules_version: Mapped[str] = mapped_column(
        String(32), default=HOSTING_RULES_VERSION, nullable=False
    )
    rules_accepted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    rules_accepted_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class HostingDatabase(Base):
    __tablename__ = "hosting_databases"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "engine",
            "database_name",
            name="uq_hosting_database_tenant_engine_name",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id"],
            ["hosting_projects.tenant_id", "hosting_projects.id"],
        ),
        UniqueConstraint("username", name="uq_hosting_database_username"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True, index=True
    )
    node_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True, index=True
    )
    engine: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    engine_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    database_name: Mapped[str] = mapped_column(String(63), nullable=False)
    username: Mapped[str] = mapped_column(String(63), nullable=False)
    encrypted_password: Mapped[str] = mapped_column(Text, nullable=False)
    pending_encrypted_password: Mapped[str | None] = mapped_column(Text, nullable=True)
    internal_host: Mapped[str | None] = mapped_column(String(253), nullable=True)
    internal_port: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_mb: Mapped[int] = mapped_column(Integer, default=1024, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default="queued", nullable=False, index=True
    )
    operation: Mapped[str] = mapped_column(
        String(24), default="provision", nullable=False
    )
    claimed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    failure_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class Source(Base):
    __tablename__ = "hosting_sources"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(index=True)
    source_type: Mapped[str]
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str]


class Audit(Base):
    __tablename__ = "hosting_audit"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(index=True)
    actor: Mapped[uuid.UUID]
    action: Mapped[str]
    resource: Mapped[str]
    resource_id: Mapped[uuid.UUID]
    details: Mapped[str]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Account(Base):
    __tablename__ = "hosting_accounts"
    tenant_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)


def initialize(engine):
    if engine.dialect.name != "postgresql":
        raise ValueError("Hosting requires dedicated PostgreSQL storage")
    with engine.begin() as connection:
        connection.execute(CreateSchema("hosting"))
        Base.metadata.create_all(connection, checkfirst=False)
