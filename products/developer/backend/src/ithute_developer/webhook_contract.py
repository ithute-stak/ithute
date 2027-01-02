"""Pure validation for disabled webhook metadata, never network I/O."""
from hashlib import sha256
import json
from pydantic import HttpUrl, ValidationError

AUDIT_PREFIX = "webhook.stage.v1."
_RECEIPT_FIELDS = frozenset({
    "request_id", "tenant_id", "client", "owner_user_id", "requested_product",
    "event", "target", "reference_id", "active", "delivery_enabled",
})


def canonical_target(value):
    """Require exact canonical HTTPS metadata with no credential/query/fragment."""
    if not isinstance(value, str):
        raise ValueError("HTTPS target required")
    try:
        url = HttpUrl(value)
    except (ValidationError, ValueError):
        raise ValueError("Invalid HTTPS target") from None
    if (str(url) != value or url.scheme != "https"
            or any(item is not None for item in
                   (url.username, url.password, url.query, url.fragment))):
        raise ValueError("Use an exact canonical HTTPS endpoint without credentials, query or fragment")
    return value

def receipt_action(receipt):
    """Bind exactly the creation receipt, including disabled-delivery flags."""
    if (set(receipt) != _RECEIPT_FIELDS
            or receipt["active"] is not False or receipt["delivery_enabled"] is not False
            or any(not isinstance(receipt[key], str) or not receipt[key]
                   for key in _RECEIPT_FIELDS - {"active", "delivery_enabled"})):
        raise ValueError("Invalid disabled webhook receipt")
    return AUDIT_PREFIX + sha256(json.dumps(receipt, sort_keys=True,
                                            separators=(",", ":")).encode()).hexdigest()
