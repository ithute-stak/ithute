"""Versioned, non-credential local Identity withdrawal review contract."""

from hashlib import sha256
import json
import re

HEX = re.compile(r"[0-9a-f]{64}")
PRODUCT = "identity"


def _valid_identity(value):
    return (isinstance(value, str) and 1 <= len(value) <= 256
            and value == value.strip() and value.isprintable())


class WithdrawalPolicy:
    """Trusted configuration: explicit local accounts, never browser grants."""

    def __init__(self, accounts):
        if isinstance(accounts, (str, bytes)):
            raise ValueError("Explicit tenant/subject pairs required")
        pairs = []
        for pair in accounts:
            if (not isinstance(pair, (list, tuple)) or len(pair) != 2
                    or not all(_valid_identity(x) for x in pair)):
                raise ValueError("Explicit tenant/subject pairs required")
            pairs.append(tuple(pair))
        if len(set(pairs)) != len(pairs):
            raise ValueError("Duplicate withdrawal account")
        self._accounts = frozenset(pairs)

    def permits(self, tenant, subject):
        return (tenant, subject) in self._accounts


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=True, sort_keys=True,
                             separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def make_review(*, account, tenant, subject, issuer, external, sessions):
    """No issuer, external subject, account key or session digest leaves the server."""
    keys = list(sessions)
    if (len(keys) > 256
            or not all(isinstance(k, str) and HEX.fullmatch(k) for k in keys)
            or len(set(keys)) != len(keys)):
        raise ValueError("Unreviewable sessions")
    keys.sort()
    return {
        "version": 1, "product": PRODUCT, "tenant": tenant, "subject": subject,
        "review": digest(["identity-withdrawal-v1", account, tenant, subject,
                          issuer, external, keys]),
        "sessions": len(keys),
    }


def make_receipt(review, recorded_at):
    result = dict(review, withdrawn=True, recorded_at=recorded_at)
    result["receipt_digest"] = digest(result)
    return result


def validate_receipt(value, tenant, subject):
    fields = {"version", "product", "tenant", "subject", "review", "sessions",
              "withdrawn", "recorded_at", "receipt_digest"}
    if (not isinstance(value, dict) or set(value) != fields
            or type(value["version"]) is not int or value["version"] != 1
            or value["product"] != PRODUCT or value["tenant"] != tenant
            or value["subject"] != subject or value["withdrawn"] is not True
            or not isinstance(value["review"], str) or not HEX.fullmatch(value["review"])
            or type(value["sessions"]) is not int or not 0 <= value["sessions"] <= 256
            or type(value["recorded_at"]) is not int or not 0 < value["recorded_at"] <= 253402300799
            or not isinstance(value["receipt_digest"], str)
            or value["receipt_digest"] != digest({k: v for k, v in value.items()
                                                   if k != "receipt_digest"})):
        raise ValueError("Identity withdrawal receipt unavailable")
    return value
