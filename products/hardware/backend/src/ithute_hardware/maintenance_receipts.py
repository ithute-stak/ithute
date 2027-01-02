"""Opt-in, insert-only Hardware maintenance receipt extension.

The base Hardware V1 storage and V2 index migration remain unchanged.
Operators explicitly prepare and stage this version in a caller-owned
transaction. No startup DDL or attempt to reconstruct legacy receipts.
"""
from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text

from ithute_shared.schema_migrations import MigrationConflict, Reference, _catalog, digest
from .migrations import PLAN, prepare_reference as prepare_native_reference

SCHEMA = "hardware_receipts_v1"
FIELDS = ("tenant_id", "equipment_id", "server_id", "tag", "name", "revision",
          "previous", "until", "audit_id")


@dataclass(frozen=True)
class ReceiptReference:
    native: Reference
    shape: str


def _shape(db):
    return digest(_catalog(db, SCHEMA))


def _exists(db):
    return db.scalar(text("SELECT to_regnamespace(:schema) IS NOT NULL"),
                     {"schema": SCHEMA})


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


def prepare_reference(engine):
    """Create only in a separately prepared fresh disposable reference DB."""
    native = prepare_native_reference(engine)
    with engine.begin() as db:
        PLAN._lock(db)
        _create(db)
        return ReceiptReference(native, _shape(db))


def stage(db, approved):
    """Apply/replay the reviewed extension without changing legacy tables.

    A separately created reference determines the exact extension shape.
    Accept the known native V1 or journaled V2 shape only. A rollback of
    this caller-owned transaction removes just the uncommitted extension.
    There is no destructive downgrade, including for a populated extension.
    """
    if (not isinstance(approved, ReceiptReference) or not isinstance(approved.native, Reference)
            or approved.native.plan != PLAN.identity):
        raise MigrationConflict("Incorrect Hardware receipt reference")
    PLAN._transaction(db)
    with db.begin_nested():
        PLAN._lock(db)
        if PLAN._journal_exists(db):
            PLAN._verify_journal(db, approved.native)
            PLAN._history(db, approved.native)
        elif PLAN._fingerprints(db)[0] != approved.native.v1:
            raise MigrationConflict("Unreviewed Hardware base")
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
        """), {"schema": SCHEMA}):
            raise MigrationConflict("Unexpected receipt ownership, routine or public access")
        return not existing


def append(db, *, change, event, actor):
    """Append inside the same uncommitted transaction as state and audit."""
    payload = change.model_dump()
    if (event.actor != actor or event.action != "maintenance"
            or event.reference != payload["equipment_id"]
            or event.equipment_id != payload["equipment_id"]):
        raise ValueError("Receipt audit association differs")
    db.execute(text("""
        INSERT INTO hardware_receipts_v1.maintenance
            (audit_id, tenant_id, equipment_id, server_id, actor, tag, name,
             revision, previous, until)
        VALUES (:audit_id,:tenant_id,:equipment_id,:server_id,:actor,:tag,:name,
                :revision,:previous,:until)
    """), {**payload, "audit_id": event.id, "actor": actor})


def unavailable(status=404):
    return HTTPException(status, "Exact maintenance receipt unavailable",
                         headers={"Cache-Control": "private, no-store"})


def receipt(scope, equipment_id: UUID, revision: int):
    db, tenant, actor = scope
    # Stored original fields, not today's window or directory. Join current
    # tenant ownership and the exact historical audit in the same statement.
    row = db.execute(text("""
        SELECT r.tenant_id,r.equipment_id,r.server_id,r.tag,r.name,r.revision,
               r.previous,r.until,r.audit_id,
               a.actor AS audit_actor,a.action AS audit_action,
               a.reference AS audit_reference,a.equipment_id AS audit_equipment
        FROM hardware_receipts_v1.maintenance AS r
        JOIN hardware.equipment AS e ON e.id=r.equipment_id AND e.tenant_id=r.tenant_id
        LEFT JOIN hardware.audit AS a ON a.id=r.audit_id
        WHERE r.tenant_id=:tenant AND r.actor=:actor
              AND r.equipment_id=:equipment AND r.revision=:revision
    """), {"tenant": tenant, "actor": actor, "equipment": equipment_id,
           "revision": revision}).mappings().one_or_none()
    if row is None:
        raise unavailable()
    if (row["audit_actor"] != actor or row["audit_action"] != "maintenance"
            or row["audit_reference"] != equipment_id or row["audit_equipment"] != equipment_id):
        raise unavailable(409)
    return {name: row[name] for name in FIELDS}
