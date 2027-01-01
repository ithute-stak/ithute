"""Exact append-only reviewed registration delta on disposable snapshots."""
import json
from collections import Counter
from uuid import UUID, NAMESPACE_URL, uuid5

EQUIPMENT = ("hardware", "equipment")
AUDIT = ("hardware", "audit")


def expected_id(tenant, actor, server, tag, name):
    parts = [str(tenant), str(actor), str(server), tag, name]
    return str(uuid5(NAMESPACE_URL, "ithute.hardware.registration.v1:" +
                     json.dumps(parts, ensure_ascii=True, separators=(",", ":"))))


def exact_registrations(before, after, receipts):
    expected_tables = {("hardware", t) for t in ("accounts", "equipment", "audit",
                                                 "readings", "incidents")}
    if before.keys() != after.keys() or not expected_tables <= before.keys() or not receipts:
        raise ValueError("Incomplete registration reconciliation")
    equipment, audit = {}, {}
    for receipt, actor in receipts:
        if set(receipt) != {"tenant_id", "equipment_id", "server_id", "tag", "name",
                            "registered", "audit_id"} or receipt["registered"] is not True:
            raise ValueError("Incomplete registration receipt")
        tenant, key, server, tag, name, event = (receipt[k] for k in
            ("tenant_id", "equipment_id", "server_id", "tag", "name", "audit_id"))
        if any(str(UUID(v)) != v or UUID(v).int == 0 for v in (tenant, key, server, event, actor)):
            raise ValueError("Invalid reviewed registration identity")
        if key != expected_id(tenant, actor, server, tag, name) or key in equipment or event in audit:
            raise ValueError("Wrong or duplicated reviewed registration")
        equipment[key] = dict(id=key, tenant_id=tenant, server_id=server, tag=tag,
                              name=name, retired=False, maintenance_until=None, last_seen=None)
        audit[event] = dict(id=event, equipment_id=key, actor=actor,
                            action="register", reference=key)
    expected = {EQUIPMENT: equipment, AUDIT: audit}
    for table, original in before.items():
        old, new = Counter(original), Counter(after[table])
        if old - new:
            raise ValueError("Prior Hardware row changed")
        added = [json.loads(row) for row in (new-old).elements()]
        wanted = expected.get(table, {})
        if len(added) != len(wanted):
            raise ValueError("Unexpected Hardware table delta")
        for row in added:
            want = wanted.get(row.get("id"))
            if want is None:
                raise ValueError("Wrong reviewed row identity")
            if table == AUDIT:
                if not isinstance(row.get("created_at"), str) or not row["created_at"]:
                    raise ValueError("Missing audit timestamp")
                row = {k: v for k, v in row.items() if k != "created_at"}
            if json.dumps(row, sort_keys=True, allow_nan=False) != json.dumps(want, sort_keys=True, allow_nan=False):
                raise ValueError("Wrong scoped reviewed row")
        if len({json.loads(row)["id"] for row in (new-old).elements()}) != len(wanted):
            raise ValueError("Duplicate reviewed row identity")
    return len(equipment)
