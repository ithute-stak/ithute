"""Canonical profile comparison and current-receipt identities (not credentials)."""
import hashlib
import json
from uuid import uuid5


def canonical_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True).encode()).hexdigest()


def review_token(snapshot):
    return canonical_hash({"version": 1, "snapshot": snapshot})


def request_digest(review, changes):
    return canonical_hash({"version": 1, "review": review, "changes": changes})


def event_identity(tenant, actor, request_id, digest, snapshot):
    return uuid5(tenant, "customer_operations.profile_review.v1:" + canonical_hash({
        "tenant": str(tenant), "actor": str(actor), "reference": str(request_id),
        "request_digest": digest, "snapshot": snapshot,
    }))
