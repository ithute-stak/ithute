"""An exact append-only order/audit comparison for disposable Domains rehearsals."""
from collections import Counter


def order_delta(before, after, additions):
    if type(additions) is not int or additions < 1 or before.keys() != after.keys():
        raise ValueError("Invalid fixture coverage")
    expected = {("domains", "orders"), ("domains", "audit")}
    if not expected <= before.keys():
        raise ValueError("Missing order or audit table")
    for table, rows in before.items():
        old, new = Counter(rows), Counter(after[table])
        if old - new:
            raise ValueError("Existing history changed")
        count = sum((new - old).values())
        if count != (additions if table in expected else 0):
            raise ValueError("Unexpected restored table delta")
    return additions
