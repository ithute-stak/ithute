"""Per-mailbox business reference counters and encrypted receivables."""
from alembic import op
import sqlalchemy as sa

revision = "0103_imail_business"
down_revision = "0102_imail_archive"
branch_labels = depends_on = None


def upgrade():
    op.create_table("imail_series",
        sa.Column("mailbox_id", sa.Uuid(), sa.ForeignKey("mailboxes.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("series", sa.String(16), primary_key=True),
        sa.Column("number", sa.BigInteger(), nullable=False))
    op.create_table("imail_receivables",
        sa.Column("id", sa.Uuid(), sa.ForeignKey("imail_archive.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("mailbox_id", sa.Uuid(), sa.ForeignKey("mailboxes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reference_key", sa.String(64), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.UniqueConstraint("mailbox_id", "reference_key", name="uq_imail_receivable_reference"))


def downgrade():
    op.drop_table("imail_receivables")
    op.drop_table("imail_series")
