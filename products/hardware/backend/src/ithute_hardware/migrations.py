"""Versioned, opt-in native schema reference and additive indexes."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from sqlalchemy import text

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


def _initialize_reference(engine):
    if sha256(Path(storage.__file__).read_bytes()).hexdigest() != PLAN.baseline_source:
        raise MigrationConflict("Pinned V1 storage source has changed")
    PLAN.require_fresh_reference(engine)
    storage.initialize(engine)


def prepare_reference(engine):
    """Build V1 then V2 only in a separately created, disposable empty store."""
    _initialize_reference(engine)
    with engine.begin() as db:
        return PLAN.prepare_reference(db)


RECEIPT_SCHEMA = "hardware_receipts_v1"

@dataclass(frozen=True)
class ReceiptReference:
    native: object
    shape: str


def _shape(db):
    return PLAN.extension_fingerprint(db, RECEIPT_SCHEMA)


def _exists(db):
    return db.scalar(text("SELECT to_regnamespace(:schema) IS NOT NULL"),
                     {"schema": RECEIPT_SCHEMA})


def _create(db):
    if _exists(db):
        raise MigrationConflict("Receipt extension already exists")
    db.exec_driver_sql("CREATE SCHEMA hardware_receipts_v1")
    db.exec_driver_sql("REVOKE ALL ON SCHEMA hardware_receipts_v1 FROM PUBLIC")
    db.exec_driver_sql("""
        CREATE TABLE hardware_receipts_v1.maintenance (
            audit_id uuid PRIMARY KEY REFERENCES hardware.audit(id),
            tenant_id uuid NOT NULL REFERENCES hardware.accounts(tenant_id),
            equipment_id uuid NOT NULL REFERENCES hardware.equipment(id),
            server_id uuid NOT NULL,
            actor uuid NOT NULL,
            tag varchar(80) NOT NULL,
            name varchar(255) NOT NULL,
            revision integer NOT NULL CHECK (revision >= 1),
            previous integer CHECK (previous > 0),
            until integer CHECK (until > 0),
            CONSTRAINT maintenance_changed CHECK (previous IS DISTINCT FROM until),
            CONSTRAINT maintenance_equipment_revision UNIQUE (equipment_id,revision)
        )
    """)
    db.exec_driver_sql("REVOKE ALL ON TABLE hardware_receipts_v1.maintenance FROM PUBLIC")


def prepare_receipt_reference(engine):
    """Create only in a separately prepared fresh disposable reference DB."""
    _initialize_reference(engine)
    with engine.begin() as db:
        native = PLAN.prepare_reference(db)
        _create(db)
        return ReceiptReference(native, _shape(db))


def stage_receipts(db, approved):
    """Apply/replay the reviewed extension without changing legacy tables.

    A separately created reference determines the exact extension shape.
    Accept the known native V1 or journaled V2 shape only. A rollback of
    this caller-owned transaction removes just the uncommitted extension.
    There is no destructive downgrade, including for a populated extension.
    """
    if not isinstance(approved, ReceiptReference):
        raise MigrationConflict("Incorrect Hardware receipt reference")
    # Verify the caller's explicit transaction before any nested work.
    # The native public method checks the plan, locks and verifies V1/V2
    # without modifying the original migration journal or product tables.
    PLAN.verify_current(db, approved.native)
    with db.begin_nested():
        existing = _exists(db)
        if not existing:
            _create(db)
        else:
            if not db.scalar(text("SELECT to_regclass('hardware_receipts_v1.maintenance') IS NOT NULL")):
                raise MigrationConflict("Incomplete receipt extension")
            db.exec_driver_sql("LOCK TABLE hardware_receipts_v1.maintenance IN SHARE ROW EXCLUSIVE MODE")
        if _shape(db) != approved.shape:
            raise MigrationConflict("Receipt extension differs from reference")
        # Reference shape is not an authorization decision. Refuse PUBLIC
        # access explicitly; separately reviewed runtime grants may be present.
        if db.scalar(text("""
            SELECT NOT EXISTS (
                SELECT 1 FROM pg_namespace n JOIN pg_class c ON c.relnamespace=n.oid
                WHERE n.nspname=:schema AND c.relname='maintenance'
                  AND pg_get_userbyid(n.nspowner)=current_user
                  AND n.nspowner=c.relowner
            ) OR EXISTS (
                SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
                WHERE n.nspname=:schema
            ) OR EXISTS (
                SELECT 1 FROM pg_namespace n
                CROSS JOIN LATERAL aclexplode(coalesce(n.nspacl, acldefault('n',n.nspowner))) a
                WHERE n.nspname=:schema AND a.grantee=0
            ) OR EXISTS (
                SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                CROSS JOIN LATERAL aclexplode(coalesce(c.relacl, acldefault('r',c.relowner))) a
                WHERE n.nspname=:schema AND a.grantee=0
            ) OR EXISTS (
                SELECT 1 FROM pg_attribute at JOIN pg_class c ON c.oid=at.attrelid
                JOIN pg_namespace n ON n.oid=c.relnamespace
                CROSS JOIN LATERAL aclexplode(at.attacl) a
                WHERE n.nspname=:schema AND at.attnum>0 AND NOT at.attisdropped AND a.grantee=0
            )
        """), {"schema": RECEIPT_SCHEMA}):
            raise MigrationConflict("Unexpected receipt ownership, routine or public access")
        return not existing
