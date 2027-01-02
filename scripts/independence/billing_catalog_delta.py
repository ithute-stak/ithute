"""Whole-table delta oracle for synthetic Billing catalog proposal rehearsal."""
from collections import Counter
import json

PROPOSALS = ("billing", "catalog_proposals_v1")
DECISIONS = ("billing", "catalog_proposal_decisions_v1")


def validate_delta(before, after, proposals, decisions):
    if before.keys() != after.keys() or not {
        PROPOSALS, DECISIONS, ("billing", "billing_plans"),
        ("billing", "tenant_subscriptions"), ("billing", "billing_invoices"), ("billing", "usage_snapshots"),
        ("billing", "billing_payment_events"),
    } <= before.keys():
        raise ValueError("Incomplete Billing table comparison")
    for table, original in before.items():
        old, new = Counter(original), Counter(after[table])
        if old - new:
            raise ValueError("Existing Billing record changed")
        additional = [json.loads(row) for row in (new - old).elements()]
        expected = proposals if table == PROPOSALS else decisions if table == DECISIONS else []
        if len(additional) != len(expected):
            raise ValueError("Unexpected Billing table delta")
        expected_keys = {(x["tenant_id"], x["proposal_id"]): x for x in expected}
        actual_keys = {(x["tenant_id"], x["proposal_id"]): x for x in additional}
        if len(expected_keys) != len(expected) or len(actual_keys) != len(additional) or expected_keys.keys() != actual_keys.keys():
            raise ValueError("Wrong proposal identity")
        for key, want in expected_keys.items():
            actual = actual_keys[key]
            if table == PROPOSALS:
                if json.dumps(actual["snapshot"], sort_keys=True, allow_nan=False) != json.dumps(want, sort_keys=True, allow_nan=False):
                    raise ValueError("Wrong saved proposal")
            elif table == DECISIONS:
                if any(actual[field] != want[field] for field in ("reviewer", "outcome", "review")):
                    raise ValueError("Wrong saved decision")
    return len(proposals), len(decisions)
