"""Versioned, opt-in native schema reference and additive indexes."""
from hashlib import sha256
from pathlib import Path

from ithute_shared.schema_migrations import IndexSpec, MigrationConflict, MigrationPlan
from . import storage

PLAN = MigrationPlan(
    schema='customer_operations',
    baseline_source='6cb4912e26b3c5c629553ed8ae62b8a0c6ab0628af2f0528a5e66826ae8df81b',
    indexes=(
        IndexSpec('ix_native_v2_audit_ticket', 'audit', ('tenant_id', 'resource_type', 'resource_id', 'action')),
        IndexSpec('ix_native_v2_ticket_feed', 'support_tickets', ('tenant_id', 'created_at')),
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
