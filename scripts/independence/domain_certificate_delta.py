"""Strict full-snapshot append-only reconciliation of a local certificate review."""
from collections import Counter
import json
from datetime import datetime

ACTION = "certificate.review.reviewed"
DOMAINS = ("domains", "domains")
RENEWALS = ("domains", "renewal_reviews")
AUDIT = ("domains", "audit")


def delta(before, after, receipt):
    assert before.keys() == after.keys()
    assert {DOMAINS, RENEWALS, AUDIT} <= before.keys()
    review = receipt["review"]
    assert receipt["status"] == "pending" and receipt["issued"] is False
    claims = [row for row in map(json.loads, before[DOMAINS])
              if row.get("id") == review["domain_id"]]
    assert len(claims) == 1
    claim = claims[0]
    assert claim["tenant_id"] == review["tenant_id"]
    assert claim["ascii_name"] == review["name"]
    assert claim["status"] == "verified" and claim["dns_mode"] == review["dns_mode"]
    assert claim["zone_revision"] == review["zone_revision"]
    assert datetime.fromisoformat(claim["ownership_verified_at"]) == datetime.fromisoformat(review["verified_at"])
    assert not any(row.get("domain_id") == review["domain_id"] for row in map(json.loads, before[RENEWALS]))
    assert not any(row.get("id") == review["request_id"] for row in map(json.loads, before[AUDIT]))
    for table in before:
        old, new = Counter(before[table]), Counter(after[table])
        assert not old - new, table
        added = [json.loads(row) for row in (new - old).elements()]
        if table == RENEWALS:
            assert len(added) == 1
            assert (added[0]["domain_id"], added[0]["actor"]) == (review["domain_id"], review["actor_id"])
            assert datetime.fromisoformat(added[0]["requested_at"]) == datetime.fromisoformat(receipt["requested_at"])
        elif table == AUDIT:
            assert len(added) == 1
            row = added[0]
            assert (row["id"], row["tenant_id"], row["actor"], row["resource"], row["action"]) == (
                review["request_id"], review["tenant_id"], review["actor_id"], review["domain_id"], ACTION)
            assert row["details"] == receipt
        else:
            assert not added and old == new, table
