"""Version-specific business document review and mailbox activity."""
from alembic import op
import sqlalchemy as sa

revision = "0104_imail_reviews"
down_revision = "0103_imail_business"
branch_labels = depends_on = None


def upgrade():
    op.create_table("imail_reviews",
        sa.Column("document", sa.Uuid(), sa.ForeignKey("imail_archive.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("reviewer", sa.Uuid(), sa.ForeignKey("mailboxes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False))
    op.create_index("ix_imail_reviews_reviewer", "imail_reviews", ["reviewer"])
    op.create_table("imail_activity",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("mailbox_id", sa.Uuid(), sa.ForeignKey("mailboxes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("recorded", sa.DateTime(timezone=True), nullable=False),
        sa.Column("event", sa.Text(), nullable=False))
    op.create_index("ix_imail_activity_owner", "imail_activity", ["mailbox_id", "recorded"])


def downgrade():
    op.drop_table("imail_activity")
    op.drop_table("imail_reviews")
