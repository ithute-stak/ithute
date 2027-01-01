"""Versioned, opt-in native schema reference and additive indexes."""
from hashlib import sha256
from pathlib import Path

from ithute_shared.schema_migrations import IndexSpec, MigrationConflict, MigrationPlan
from . import storage

PLAN = MigrationPlan(
    schema='hardware',
    baseline_source='2e13ef00c94cf4736d3c65fef516ff60dbcfee84f1aa2fe922644977178914a8',
    indexes=(
        IndexSpec('ix_native_v2_incident_history', 'incidents', ('equipment_id', 'opened')),
        IndexSpec('ix_native_v2_ack_receipt', 'audit', ('equipment_id', 'reference', 'action', 'actor')),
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
