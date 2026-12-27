"""Private iMail Office snapshots. No changes to mailbox data."""
from alembic import op
import sqlalchemy as sa

revision = "0107_office_cloud"
down_revision = "0106_imail_accounting"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "imail_office_versions",
        sa.Column("owner", sa.String(64), primary_key=True),
        sa.Column("document", sa.String(32), primary_key=True),
        sa.Column("revision", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(4), nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
    )


def downgrade():
    op.drop_table("imail_office_versions")
