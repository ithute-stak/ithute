"""Exact append-only comparison of disposable Hosting table snapshots."""
from collections import Counter


def reservation_delta(before, after, expected, *, database_table, audit_table):
    if type(expected) is not int or expected < 1:
        raise ValueError("Explicit reservation count required")
    changes = {database_table, audit_table}
    if len(changes) != 2 or not changes <= before.keys() or before.keys() != after.keys():
        raise ValueError("Incomplete Hosting snapshot")
    for key in before:
        if key not in changes:
            if before[key] != after[key]:
                raise ValueError("Unrelated Hosting table changed")
            continue
        old, new = Counter(before[key]), Counter(after[key])
        if any(count != 1 for count in (*old.values(), *new.values())):
            raise ValueError("Duplicate snapshot row")
        if old - new or sum((new - old).values()) != expected:
            raise ValueError("Original reservation or audit changed, or extra append")
    return expected
