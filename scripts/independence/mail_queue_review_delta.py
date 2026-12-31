"""Exact append-only reconciliation for a disposable Mail Operations review pair."""
from collections import Counter

REVIEW = ("mail_operations", "queue_reviews")
AUDIT = ("mail_operations", "audit")


def review_delta(before, after, *, requests, decisions):
    if (type(requests) is not int or type(decisions) is not int
            or requests < 0 or decisions < 0
            or requests + decisions < 1):
        raise ValueError("Explicit reviewed delta required")
    if not {REVIEW, AUDIT} <= before.keys() or before.keys() != after.keys():
        raise ValueError("Incomplete Mail Operations snapshot")
    expected = {REVIEW: requests, AUDIT: requests + decisions}
    for key, rows in before.items():
        if key not in expected:
            if rows != after[key]:
                raise ValueError("Unrelated Mail Operations table changed")
            continue
        old, new = Counter(rows), Counter(after[key])
        if any(count != 1 for count in (*old.values(), *new.values())):
            raise ValueError("Duplicate snapshot row")
        if old - new or sum((new - old).values()) != expected[key]:
            raise ValueError("Changed or unexpected review history")
    return requests + decisions
