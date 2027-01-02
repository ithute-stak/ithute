import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from sqlalchemy import MetaData
from sqlalchemy.schema import CreateSchema
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    metadata = MetaData(schema="mail_operations")


def initialize(engine):
    if engine.dialect.name != "postgresql":
        raise ValueError("PostgreSQL required")
    with engine.begin() as conn:
        conn.execute(CreateSchema("mail_operations"))
        Base.metadata.create_all(conn, checkfirst=False)


class MailboxStatus(str, enum.Enum):
    active = "active"
    suspended = "suspended"
    archived = "archived"


class MailboxStorageType(str, enum.Enum):
    internal = "internal"
    external = "external"


class Mailbox(Base):
    __tablename__ = "mailboxes"
    __table_args__ = (
        UniqueConstraint("address", name="uq_mailboxes_address"),
        UniqueConstraint(
            "domain_id", "local_part", name="uq_mailboxes_domain_local_part"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("accounts.tenant_id"), index=True, nullable=False
    )
    domain_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), index=True, nullable=False
    )
    local_part: Mapped[str] = mapped_column(String(64), nullable=False)
    address: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    display_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    quota_bytes: Mapped[int] = mapped_column(
        BigInteger, default=5 * 1024**3, nullable=False
    )
    storage_type: Mapped[MailboxStorageType] = mapped_column(
        Enum(MailboxStorageType, inherit_schema=True),
        default=MailboxStorageType.internal,
        nullable=False,
        index=True,
    )
    mail_node_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("mail_nodes.id"), index=True, nullable=True
    )
    storage_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[MailboxStatus] = mapped_column(
        Enum(MailboxStatus, inherit_schema=True),
        default=MailboxStatus.active,
        nullable=False,
        index=True,
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    password_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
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


class MailAlias(Base):
    __tablename__ = "mail_aliases"
    __table_args__ = (
        UniqueConstraint(
            "source_address", "destination_address", name="uq_mail_alias_route"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("accounts.tenant_id"), index=True, nullable=False
    )
    domain_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), index=True, nullable=False
    )
    source_address: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    destination_address: Mapped[str] = mapped_column(String(320), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class DistributionGroup(Base):
    __tablename__ = "distribution_groups"
    __table_args__ = (
        UniqueConstraint("address", name="uq_distribution_groups_address"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("accounts.tenant_id"), index=True, nullable=False
    )
    domain_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), index=True, nullable=False
    )
    local_part: Mapped[str] = mapped_column(String(64), nullable=False)
    address: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    display_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    members: Mapped[list["DistributionGroupMember"]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )


class DistributionGroupMember(Base):
    __tablename__ = "distribution_group_members"
    __table_args__ = (
        UniqueConstraint(
            "group_id", "destination_address", name="uq_distribution_group_member"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("distribution_groups.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    destination_address: Mapped[str] = mapped_column(String(320), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    group: Mapped[DistributionGroup] = relationship(back_populates="members")


class Account(Base):
    __tablename__ = "accounts"
    tenant_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)


class MailNode(Base):
    __tablename__ = "mail_nodes"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.tenant_id")
    )
    hostname: Mapped[str]
    role: Mapped[str]
    status: Mapped[str]
    smtp_ready: Mapped[bool]
    imap_ready: Mapped[bool]
    tls_ready: Mapped[bool]
    backup_ready: Mapped[bool]
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.tenant_id"))
    actor: Mapped[uuid.UUID]
    action: Mapped[str]
    resource: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class PendingSync(Base):
    """One desired state per mailbox, without a credential copy or dispatcher."""

    __tablename__ = "pending_sync"
    mailbox_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("mailboxes.id"), primary_key=True
    )
    revision: Mapped[int]
    status: Mapped[str]


class QueueReview(Base):
    __tablename__ = "queue_reviews"
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.tenant_id"), primary_key=True
    )
    snapshot_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    queue_id: Mapped[str] = mapped_column(primary_key=True)
    action: Mapped[str]
    actor: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
