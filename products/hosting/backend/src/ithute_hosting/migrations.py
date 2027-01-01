"""Versioned, opt-in native schema reference and additive indexes."""
from hashlib import sha256
from pathlib import Path

from ithute_shared.schema_migrations import IndexSpec, MigrationConflict, MigrationPlan
from . import storage

PLAN = MigrationPlan(
    schema='hosting',
    baseline_source='17737b20b287d7365c5941a1210b63514a8a33db79db36df4988b9ab93eca868',
    indexes=(
        IndexSpec('ix_native_v2_project_listing', 'hosting_projects', ('tenant_id', 'created_at')),
        IndexSpec('ix_native_v2_project_audit', 'hosting_audit', ('tenant_id', 'resource', 'resource_id', 'action')),
        IndexSpec('ix_native_v2_db_project', 'hosting_databases', ('tenant_id', 'project_id')),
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
