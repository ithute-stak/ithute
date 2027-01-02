"""Explicit document-owner schema upgrade; never invoked by service startup."""
from hashlib import sha256
from pathlib import Path

from ithute_document_engine import archive, accounting
from ithute_shared.schema_migrations import IndexSpec, MigrationConflict, MigrationPlan
from . import storage

PLAN = MigrationPlan(
    schema="business_documents",
    baseline_source="bbc984e8a78a2b722aafb27645d2317574fe8d57919e443eb77a9d9f65407bca",
    indexes=(
        IndexSpec("ix_native_v2_owner_archive", "imail_archive", ("mailbox_id", "category", "updated", "id")),
        IndexSpec("ix_native_v2_owner_activity", "imail_activity", ("mailbox_id", "recorded", "id")),
        IndexSpec("ix_native_v2_reviewer_status", "imail_reviews", ("reviewer", "status")),
    ),
    journal_schema="business_documents_schema_history",
)


def prepare_reference(engine):
    """Pin all three actual V1 schema owners, then create a separate reference."""
    pins = (
        ("storage.py", storage), ("archive.py", archive), ("accounting.py", accounting),
    )
    digest = sha256(b"".join(name.encode()+b"\0"+sha256(Path(module.__file__).read_bytes()).digest()
                              for name, module in pins)).hexdigest()
    if digest != PLAN.baseline_source:
        raise MigrationConflict("Pinned Business Documents V1 definitions changed")
    PLAN.require_fresh_reference(engine)
    storage.initialize(engine)
    with engine.begin() as db:
        return PLAN.prepare_reference(db)
