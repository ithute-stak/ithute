"""Pending hosted checkouts and unique settlement claims."""
from alembic import op
import sqlalchemy as sa

revision = "0105_imail_ipay"
down_revision = "0104_imail_reviews"
branch_labels = depends_on = None


def upgrade():
    op.create_table("imail_ipay_jobs",
        sa.Column("invoice", sa.Uuid(), sa.ForeignKey("imail_receivables.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("due", sa.DateTime(timezone=True), nullable=True),
        sa.Column("settlement", sa.String(64), nullable=True, unique=True))
    op.create_index("ix_imail_ipay_jobs_due", "imail_ipay_jobs", ["due"])


def downgrade():
    op.drop_table("imail_ipay_jobs")
