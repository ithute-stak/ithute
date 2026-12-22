"""Encrypted mailbox accounting entries with related bills and payments."""
from alembic import op
import sqlalchemy as sa

revision = "0106_imail_accounting"
down_revision = "0105_imail_ipay"
branch_labels = depends_on = None


def upgrade():
    op.create_table("imail_accounting",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("mailbox_id", sa.Uuid(), sa.ForeignKey("mailboxes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reference_key", sa.String(64), nullable=False),
        sa.Column("parent_id", sa.Uuid(), sa.ForeignKey("imail_accounting.id")),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.UniqueConstraint("mailbox_id", "reference_key", name="uq_imail_accounting_reference"))
    op.create_index("ix_imail_accounting_parent", "imail_accounting", ["mailbox_id", "parent_id"])


def downgrade():
    op.drop_table("imail_accounting")
