"""Versioned, opt-in native schema reference and additive indexes."""
from hashlib import sha256
from pathlib import Path

from ithute_shared.schema_migrations import IndexSpec, MigrationConflict, MigrationPlan
from . import storage

PLAN = MigrationPlan(
    schema='domains',
    baseline_source='33f79b61431be3aa8e7a6151f9500095802f5ce4a2c8dbe28976ab8581f06911',
    indexes=(
        IndexSpec('ix_native_v2_order_review', 'orders', ('tenant_id', 'domain_name', 'created_at', 'id')),
        IndexSpec('ix_native_v2_order_audit', 'audit', ('tenant_id', 'resource', 'action')),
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
