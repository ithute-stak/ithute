"""Ithute corporate books, independent of tenant/mailbox data."""

from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class Account(Base):
    __tablename__ = "gl_accounts"
    __table_args__ = (
        CheckConstraint("kind IN ('asset','liability','equity','income','expense')"),
    )
    code: Mapped[str] = mapped_column(String(48), primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(16))
    currency: Mapped[str] = mapped_column(String(3))
    active: Mapped[bool] = mapped_column(default=True)


class Journal(Base):
    __tablename__ = "gl_journals"
    __table_args__ = (
        CheckConstraint("line_count >= 2"),
        CheckConstraint("reversal_of <> id"),
        Index("ix_gl_date", "posted_on", "id"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    reference: Mapped[str] = mapped_column(String(160), unique=True)
    posted_on: Mapped[date]
    description: Mapped[str] = mapped_column(String(500))
    currency: Mapped[str] = mapped_column(String(3))
    actor_id: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    reversal_of: Mapped[UUID | None] = mapped_column(
        ForeignKey("gl_journals.id"), unique=True
    )
    line_count: Mapped[int]


class Posting(Base):
    __tablename__ = "gl_postings"
    __table_args__ = (
        CheckConstraint("position > 0"),
        CheckConstraint(
            "(debit_minor > 0 AND credit_minor = 0) OR (credit_minor > 0 AND debit_minor = 0)"
        ),
        Index("ix_gl_account", "account", "journal_id"),
    )
    journal_id: Mapped[UUID] = mapped_column(
        ForeignKey("gl_journals.id"), primary_key=True
    )
    position: Mapped[int] = mapped_column(primary_key=True)
    account: Mapped[str] = mapped_column(ForeignKey("gl_accounts.code"))
    debit_minor: Mapped[int] = mapped_column(BigInteger)
    credit_minor: Mapped[int] = mapped_column(BigInteger)


class PostingPolicy(Base):
    """Append one validated snapshot per configuration change."""

    __tablename__ = "gl_posting_policies"
    version: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    settings_json: Mapped[str] = mapped_column()
    actor_id: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class SourcePosting(Base):
    __tablename__ = "gl_source_postings"
    event: Mapped[str] = mapped_column(String(24), primary_key=True)
    source_id: Mapped[UUID] = mapped_column(primary_key=True)
    journal_id: Mapped[UUID] = mapped_column(ForeignKey("gl_journals.id"), unique=True)
    policy_version: Mapped[int] = mapped_column(
        ForeignKey("gl_posting_policies.version")
    )
