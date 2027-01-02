"""Whole-table insert-only proof for the disposable registration rehearsal."""

from collections import Counter


def registration_delta(before, after, additions):
    expected = {("hardware", name) for name in ("accounts", "equipment", "audit", "readings", "incidents")}
    inserted = {("hardware", "equipment"), ("hardware", "audit")}
    if type(additions) is not int or additions < 1 or before.keys() != after.keys() or not expected <= before.keys():
        raise ValueError("Incomplete fixture coverage")
    for table, rows in before.items():
        old, new = Counter(rows), Counter(after[table])
        if old - new:
            raise ValueError("Existing row changed")
        if sum((new - old).values()) != (additions if table in inserted else 0):
            raise ValueError("Unexpected registration delta")
    return additions
