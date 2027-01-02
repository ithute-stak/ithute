"""Join independent Office snapshot and financial posting histories."""
revision = "0109_office_ledger_merge"
down_revision = ("0107_office_cloud", "0108_finance_posting")
branch_labels = depends_on = None


def upgrade():
    pass


def downgrade():
    pass
