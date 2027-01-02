"""Versioned, opt-in native schema reference and additive indexes."""
from hashlib import sha256
from pathlib import Path

from ithute_shared.schema_migrations import IndexSpec, MigrationConflict, MigrationPlan
from . import storage

PLAN = MigrationPlan(
    schema='mail_operations',
    baseline_source='6323f129627a9f3bc2645b117680c388ea3899949ea2593b0cb64f9c352a84cc',
    indexes=(
        IndexSpec('ix_native_v2_mailbox_listing', 'mailboxes', ('tenant_id', 'address')),
        IndexSpec('ix_native_v2_queue_identity', 'queue_reviews', ('tenant_id', 'queue_id', 'created_at')),
        IndexSpec('ix_native_v2_queue_audit', 'audit', ('tenant_id', 'resource', 'created_at', 'action')),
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
