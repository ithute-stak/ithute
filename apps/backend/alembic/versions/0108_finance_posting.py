"""Versioned corporate posting policies and unique source links."""

import sqlalchemy as sa

from alembic import op

revision = "0108_finance_posting"
down_revision = "0107_general_ledger"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "gl_posting_policies",
        sa.Column("version", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("settings_json", sa.String(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_table(
        "gl_source_postings",
        sa.Column("event", sa.String(24), primary_key=True),
        sa.Column("source_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "journal_id",
            sa.Uuid(),
            sa.ForeignKey("gl_journals.id"),
            unique=True,
            nullable=False,
        ),
        sa.Column(
            "policy_version",
            sa.Integer(),
            sa.ForeignKey("gl_posting_policies.version"),
            nullable=False,
        ),
    )
    for table in ("gl_posting_policies", "gl_source_postings"):
        op.execute(
            f"CREATE TRIGGER gl_immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION gl_guard()"
        )


def downgrade():
    op.drop_table("gl_source_postings")
    op.drop_table("gl_posting_policies")
