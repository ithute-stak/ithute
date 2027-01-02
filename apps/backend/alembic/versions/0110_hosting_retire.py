"""Permit the existing failover queue to retire the old placement."""
from alembic import op
import sqlalchemy as sa

revision = "0110_hosting_retire"
down_revision = "0109_office_ledger_merge"
branch_labels = depends_on = None

TABLE = "hosting_project_operations"
CONSTRAINT = "ck_hosting_project_operation_kind"


def _replace(condition):
    op.drop_constraint(CONSTRAINT, TABLE, type_="check")
    op.create_check_constraint(CONSTRAINT, TABLE, condition)


def upgrade():
    _replace("operation IN ('restart','logs','retire')")


def downgrade():
    # Never discard queued work or operation history to force a rollback.
    if op.get_bind().scalar(sa.text(
        "SELECT EXISTS (SELECT 1 FROM hosting_project_operations WHERE operation = 'retire')"
    )):
        raise RuntimeError("Cannot downgrade while hosting retirement records exist")
    _replace("operation IN ('restart','logs')")
