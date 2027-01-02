"""Versioned, opt-in native schema reference and additive indexes."""
from hashlib import sha256
from pathlib import Path

from ithute_shared.schema_migrations import IndexSpec, MigrationConflict, MigrationPlan
from . import storage

PLAN = MigrationPlan(
    schema='developer',
    baseline_source='cd020ab9ff2b042a7fa19b4fc07418083e4a3e5dcc67a7b093b7eb2215df0569',
    indexes=(
        IndexSpec('ix_native_v2_request_review', 'access_requests', ('tenant_id', 'status', 'created_at', 'id')),
        IndexSpec('ix_native_v2_audit_receipt', 'audit', ('tenant_id', 'resource_type', 'resource_id', 'action')),
    ),
)


def prepare_reference(engine):
    """Build V1 then V2 only in a separately created, disposable empty store."""
    if sha256(Path(storage.__file__).read_bytes()).hexdigest() != PLAN.baseline_source:
        raise MigrationConflict("Pinned V1 storage source has changed")
    PLAN.require_fresh_reference(engine)
    storage.initialize(engine)
    with engine.begin() as db:
        return PLAN.prepare_reference(db)
