"""Runtime append and read of explicitly staged Hardware maintenance receipts.

No migration capability is imported by this runtime module. Preparation
and shape/grant validation belong to the separate native migrations module.
"""
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text

FIELDS = ("tenant_id", "equipment_id", "server_id", "tag", "name", "revision",
          "previous", "until", "audit_id")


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
