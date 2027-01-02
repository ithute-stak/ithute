"""Exact full-store comparison of a synthetic Hardware operator lifecycle."""
import json
from .reviewed_workload import additions, unchanged_except

PRODUCT = "hardware"


def rows_by_id(state, table):
    rows = [json.loads(value) for value in state[PRODUCT, table]]
    result = {row["id"]: row for row in rows}
    assert len(result) == len(rows)
    return result


def exact_state(before, after, main, retiring, alert, winning, operator, reviewer):
    unchanged_except(before, after, {(PRODUCT,n) for n in ("equipment","incidents","audit")})
    equipment = rows_by_id(before,"equipment")
    expected = {key: dict(value) for key,value in equipment.items()}
    expected[main]["maintenance_until"] = None
    expected[retiring]["retired"] = True
    assert rows_by_id(after,"equipment") == expected
    incidents = rows_by_id(before,"incidents")
    expected_incidents = {key:dict(value) for key,value in incidents.items()}
    expected_incidents[alert]["acknowledged_by"] = winning
    expected_incidents[alert]["suppressed"] = False
    assert rows_by_id(after,"incidents") == expected_incidents
    events = additions(before,after,(PRODUCT,"audit"),4)
    assert sorted((r["action"],r["equipment_id"],r["reference"],r["actor"]) for r in events) == sorted([
        ("maintenance",main,main,operator), ("maintenance",main,main,operator),
        ("acknowledge",main,alert,winning), ("retire",retiring,retiring,reviewer)])
    return events
