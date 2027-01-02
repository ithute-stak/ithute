"""Complete explicit Billing V1/V2 schema; never called from application startup."""
from hashlib import sha256
from pathlib import Path

from ithute_shared.schema_migrations import IndexSpec, MigrationConflict, MigrationPlan, VarcharAnyCheck
from . import database as storage

REFERENCE_FILES = ("database.py", "models.py")
PLAN = MigrationPlan(
    schema="billing",
    baseline_source="440a58f02f65e4ca0189c01e4cbbe0159da8f769b8052fad3e8980459f2354bb",
    indexes=(
        IndexSpec("ix_native_v2_billing_invoices", "billing_invoices", ("tenant_id", "created_at", "id")),
        IndexSpec("ix_native_v2_billing_events", "billing_payment_events", ("tenant_id", "received_at", "id")),
        IndexSpec("ix_native_v2_catalog_history", "catalog_proposals_v1", ("tenant_id", "created_at", "proposal_id")),
    ),
    # Exact equivalent catalog rows measured in the disposable PostgreSQL
    # dump/restore rehearsal. The underlying pinned DDL is unchanged.
    varchar_checks=(
        VarcharAnyCheck("catalog_proposal_decisions_v1", "catalog_proposal_outcome", "outcome", ("approved", "rejected")),
        VarcharAnyCheck("local_trial_history_v1", "local_trial_operation", "operation", ("start", "cancel")),
    ),
)


def prepare_reference(engine):
    """Fresh independent reference, including all opted-in native table sets."""
    root = Path(__file__).resolve().parent
    digest = sha256(b"".join(name.encode()+b"\0"+sha256((root/name).read_bytes()).digest()
                              for name in REFERENCE_FILES)).hexdigest()
    if digest != PLAN.baseline_source:
        raise MigrationConflict("Pinned Billing V1 definitions changed")
    PLAN.require_fresh_reference(engine)
    storage.initialize(engine)
    storage.provision_drafts(engine)
    storage.provision_catalog_proposals(engine)
    storage.provision_trials(engine)
    with engine.begin() as db:
        return PLAN.prepare_reference(db)
