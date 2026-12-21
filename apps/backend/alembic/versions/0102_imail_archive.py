"""Encrypted iMail document forms and business profiles."""
from alembic import op
import sqlalchemy as sa

revision = "0102_imail_archive"
down_revision = "0101_dnssec_incidents"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "imail_archive",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("mailbox_id", sa.Uuid(), sa.ForeignKey("mailboxes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category", sa.String(12), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("updated", sa.DateTime(timezone=True), nullable=False),
        sa.Column("caption", sa.Text(), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
    )
    op.create_index("ix_imail_archive_owner", "imail_archive", ["mailbox_id", "category", "updated"])


def downgrade():
    op.drop_table("imail_archive")
