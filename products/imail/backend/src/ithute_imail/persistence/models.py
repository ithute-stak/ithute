"""iMail-owned PostgreSQL metadata. Platform identities remain opaque UUIDs."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from ..business import accounting, archive, checkout


class Base(DeclarativeBase):
    pass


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
        UUID(as_uuid=True), index=True, nullable=False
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
        Enum(MailboxStorageType),
        default=MailboxStorageType.internal,
        nullable=False,
        index=True,
    )
    mail_node_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), index=True, nullable=True
    )
    storage_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[MailboxStatus] = mapped_column(
        Enum(MailboxStatus), default=MailboxStatus.active, nullable=False, index=True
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


class ConnectedMailAccount(Base):
    __tablename__ = "connected_mail_accounts"
    __table_args__ = (
        UniqueConstraint(
            "mailbox_id", "address", name="uq_connected_mail_account_mailbox_address"
        ),
        Index("ix_connected_mail_account_mailbox_status", "mailbox_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    mailbox_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("mailboxes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider: Mapped[str] = mapped_column(String(40), nullable=False, default="custom")
    address: Mapped[str] = mapped_column(String(320), nullable=False)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    auth_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="password"
    )

    # Passwords/app-passwords are only persisted after explicit opt-in. OAuth
    # refresh/access tokens are protected with the same application encryption
    # primitive used for other Webmail secrets and are never returned by APIs.
    credential_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    oauth_refresh_token_encrypted: Mapped[str | None] = mapped_column(
        Text, nullable=True
    )
    oauth_access_token_encrypted: Mapped[str | None] = mapped_column(
        Text, nullable=True
    )
    oauth_access_token_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    oauth_scopes_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    imap_host: Mapped[str] = mapped_column(String(253), nullable=False)
    imap_port: Mapped[int] = mapped_column(Integer, nullable=False, default=993)
    imap_security: Mapped[str] = mapped_column(
        String(20), nullable=False, default="ssl"
    )
    smtp_host: Mapped[str] = mapped_column(String(253), nullable=False)
    smtp_port: Mapped[int] = mapped_column(Integer, nullable=False, default=587)
    smtp_security: Mapped[str] = mapped_column(
        String(20), nullable=False, default="starttls"
    )

    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    sync_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_connected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_sync_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class MailSnooze(Base):
    __tablename__ = "mail_snoozes"
    __table_args__ = (
        UniqueConstraint(
            "mailbox_id",
            "source_key",
            "folder",
            "message_uid",
            name="uq_mail_snooze_source_message",
        ),
        Index("ix_mail_snooze_mailbox_wake", "mailbox_id", "wake_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    mailbox_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("mailboxes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    connected_account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True, index=True
    )
    source_key: Mapped[str] = mapped_column(
        String(80), nullable=False, default="hosted"
    )
    folder: Mapped[str] = mapped_column(String(255), nullable=False, default="INBOX")
    message_uid: Mapped[str] = mapped_column(String(128), nullable=False)
    message_id: Mapped[str | None] = mapped_column(String(998), nullable=True)
    wake_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ScheduledMail(Base):
    __tablename__ = "scheduled_mail"
    __table_args__ = (
        Index("ix_scheduled_mail_due", "status", "scheduled_at"),
        Index("ix_scheduled_mail_mailbox_created", "mailbox_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    mailbox_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("mailboxes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    connected_account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True, index=True
    )
    source_key: Mapped[str] = mapped_column(
        String(80), nullable=False, default="hosted"
    )
    to_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    cc_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    bcc_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    subject: Mapped[str] = mapped_column(String(998), nullable=False, default="")
    body_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    body_html: Mapped[str] = mapped_column(Text, nullable=False, default="")
    attachments_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    request_read_receipt: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    # Hosted-mail scheduled sends need a transient encrypted mailbox secret so
    # delivery can continue after the browser session closes. It is erased as
    # soon as the job is sent, cancelled or permanently fails.
    auth_secret_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    scheduled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="queued", index=True
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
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


class MailReadReceiptEvidence(Base):
    """Untrusted MDN evidence; never equate a row with recipient reading."""

    __tablename__ = "mail_read_receipt_evidence"
    __table_args__ = (
        UniqueConstraint("mailbox_id", "evidence_key", name="uq_mail_mdn_mailbox_key"),
        Index("ix_mail_mdn_message", "mailbox_id", "original_message_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    mailbox_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("mailboxes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    original_message_id: Mapped[str] = mapped_column(String(998), nullable=False)
    recipient: Mapped[str] = mapped_column(String(320), nullable=False)
    disposition: Mapped[str] = mapped_column(String(32), nullable=False)
    evidence_status: Mapped[str] = mapped_column(
        String(48), nullable=False, default="unverified_read_claim"
    )
    evidence_key: Mapped[str] = mapped_column(String(128), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class MailboxRule(Base):
    __tablename__ = "mailbox_rules"
    __table_args__ = (
        UniqueConstraint("mailbox_id", "name", name="uq_mailbox_rule_name"),
        Index("ix_mailbox_rule_mailbox_enabled", "mailbox_id", "enabled"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    mailbox_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("mailboxes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    connected_account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    conditions_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    actions_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    run_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class MailRelationship(Base):
    __tablename__ = "mail_relationships"
    __table_args__ = (
        UniqueConstraint(
            "mailbox_id", "peer_address", name="uq_mail_relationship_mailbox_peer"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), index=True, nullable=False
    )
    mailbox_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("mailboxes.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    peer_address: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    state: Mapped[str] = mapped_column(
        String(24), default="new", nullable=False, index=True
    )
    messages_sent: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    replies_received: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    first_contact_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_reply_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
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


class MailMigrationJob(Base):
    __tablename__ = "mail_migration_jobs"
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), index=True, nullable=False
    )
    mailbox_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("mailboxes.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    source_provider: Mapped[str] = mapped_column(String(40), nullable=False)
    source_host: Mapped[str] = mapped_column(String(253), nullable=False)
    source_port: Mapped[int] = mapped_column(Integer, default=993, nullable=False)
    source_username: Mapped[str] = mapped_column(String(320), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default="queued", index=True, nullable=False
    )
    folders_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    folders_done: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    messages_copied: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    bytes_copied: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


metadata = Base.metadata
documents, series, receivables, activity, reviews = archive.register_tables(metadata)
entries = accounting.register_tables(metadata)
checkout_jobs = checkout.register_tables(metadata)

# Foreign keys on a UUID alone would allow another mailbox's account or parent.
for table, scope in (
    (Mailbox.__table__, "tenant_id"),
    (ConnectedMailAccount.__table__, "mailbox_id"),
    (documents, "mailbox_id"),
    (entries, "mailbox_id"),
):
    table.append_constraint(UniqueConstraint("id", scope))

for model in (ConnectedMailAccount, MailRelationship, MailMigrationJob):
    model.__table__.append_constraint(
        ForeignKeyConstraint(
            ["mailbox_id", "tenant_id"],
            ["mailboxes.id", "mailboxes.tenant_id"],
            ondelete="CASCADE",
        )
    )

for model in (MailboxRule, MailSnooze, ScheduledMail):
    # Never turn a pending connected delivery into hosted mail on disconnect.
    model.__table__.append_constraint(
        ForeignKeyConstraint(
            ["connected_account_id", "mailbox_id"],
            ["connected_mail_accounts.id", "connected_mail_accounts.mailbox_id"],
            ondelete="NO ACTION" if model is ScheduledMail else "CASCADE",
        )
    )

for model in (MailSnooze, ScheduledMail):
    hosted = "source_key = 'hosted'"
    if model is ScheduledMail:
        hosted += " OR source_key ~ '^hosted:draft:[0-9]+:[0-9]+$'"
    model.__table__.append_constraint(
        CheckConstraint(
            f"(connected_account_id IS NULL AND ({hosted})) OR "
            "(connected_account_id IS NOT NULL AND source_key = connected_account_id::text)"
        )
    )

receivables.append_constraint(
    ForeignKeyConstraint(
        ["id", "mailbox_id"],
        ["imail_archive.id", "imail_archive.mailbox_id"],
        ondelete="CASCADE",
    )
)
entries.append_constraint(
    ForeignKeyConstraint(
        ["parent_id", "mailbox_id"],
        ["imail_accounting.id", "imail_accounting.mailbox_id"],
        deferrable=True,
        initially="DEFERRED",
    )
)

# Permit streaming a parent and its corrections in any order, within one transaction.
for reference in entries.c.parent_id.foreign_keys:
    reference.constraint.deferrable = True
    reference.constraint.initially = "DEFERRED"
