"""Reconcile every receipt in a bounded concurrent workload against complete tables."""
from collections import Counter
import json


def _indexed(rows, column):
    index = {json.loads(row)[column]: row for row in rows}
    if len(index) != len(rows):
        raise AssertionError(f"Duplicate {column} in snapshot")
    return index


def reconcile_batch(before, after, receipts, *, changed, added, subject_key, single_delta):
    """Only project rows may change; new audit/renewal rows must be exact.

    Derive single-transaction projections from raw actual final rows, rather
    than manufacturing expected history. Require the composed projection to
    equal every final table as an unordered multiset, including untouched rows.
    """
    if before.keys() != after.keys() or not (set(changed) | set(added)) <= before.keys():
        raise AssertionError("Snapshot table layout changed")
    if set(changed) & set(added):
        raise AssertionError("Ambiguous snapshot policy")
    references = [r["review"]["request_id"] for r in receipts]
    subjects = [r["review"][subject_key] for r in receipts]
    if not references or len(set(references)) != len(references) or len(set(subjects)) != len(subjects):
        raise AssertionError("Missing or duplicate real receipt references or subjects")
    current = {table: list(rows) for table, rows in before.items()}
    final_indexes = {
        table: _indexed(after[table], column)
        for table, (column, _review_key) in {**changed, **added}.items()
    }
    for receipt in receipts:
        review = receipt["review"]
        future = dict(current)
        for table, (column, review_key) in changed.items():
            key = review[review_key]
            existing = _indexed(current[table], column)
            if key not in existing or key not in final_indexes[table]:
                raise AssertionError("Missing changed subject")
            existing[key] = final_indexes[table][key]
            future[table] = sorted(existing.values())
        for table, (column, review_key) in added.items():
            key = review[review_key]
            existing = _indexed(current[table], column)
            if key in existing or key not in final_indexes[table]:
                raise AssertionError("Unexpected prior or missing appended row")
            existing[key] = final_indexes[table][key]
            future[table] = sorted(existing.values())
        single_delta(current, future, receipt)
        current = future
    for table, rows in after.items():
        if Counter(current[table]) != Counter(rows):
            raise AssertionError(f"Unreconciled final table: {table}")
