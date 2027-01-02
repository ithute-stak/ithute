"""Versioned, opt-in native schema reference and additive indexes."""
from hashlib import sha256
from pathlib import Path

from ithute_shared.schema_migrations import IndexSpec, MigrationConflict, MigrationPlan
from . import storage

PLAN = MigrationPlan(
    schema='operations',
    baseline_source='2d38a94f546c70375eb1e3c7e3f3076814ec98e8124474f48adecdb310c22555',
    indexes=(
        IndexSpec('ix_native_v2_open_incident', 'incidents', ('server_id', 'status', 'opened_at', 'id')),
        IndexSpec('ix_native_v2_incident_history', 'incidents', ('server_id', 'opened_at')),
        IndexSpec('ix_native_v2_audit_receipt', 'audit', ('server_id', 'reference', 'action')),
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
