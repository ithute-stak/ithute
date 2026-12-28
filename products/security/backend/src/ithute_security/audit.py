"""Version-one ledger encoding. Each runtime provides its own signer."""

import hmac
import json
from typing import Any

_INTEGRITY_VERSION = 1
_ALLOWED_METADATA_KEYS = {
    "client_ip",
    "user_agent",
    "request_id",
    "outcome",
    "retry_after",
}


def audit_metadata(client_ip, user_agent, request_id, outcome, retry_after):
    metadata = {
        "client_ip": (client_ip or "unknown")[:64],
        "user_agent": (user_agent or "")[:512],
        "request_id": (request_id or "")[:64],
        "outcome": outcome[:64],
    }
    if retry_after is not None:
        metadata["retry_after"] = max(0, int(retry_after))
    metadata = {
        key: value for key, value in metadata.items() if key in _ALLOWED_METADATA_KEYS
    }
    return metadata


def parse_metadata(value: str | None) -> dict[str, Any]:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return {"_raw": value}
    return parsed if isinstance(parsed, dict) else {"_value": parsed}


def _without_integrity(metadata: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in metadata.items()
        if not key.startswith("_audit_integrity_")
    }


def canonical(row, metadata: dict[str, Any], prev_signature: str) -> bytes:
    value = {
        "tenant_id": str(row.tenant_id) if row.tenant_id else None,
        "actor_user_id": str(row.actor_user_id) if row.actor_user_id else None,
        "action": row.action,
        "resource_type": row.resource_type,
        "resource_id": row.resource_id,
        "metadata": _without_integrity(metadata),
        "prev_signature": prev_signature,
        "version": _INTEGRITY_VERSION,
    }
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def sign_entry(target, prev_signature, sign):
    metadata = parse_metadata(target.metadata_json)
    metadata = _without_integrity(metadata)
    metadata["_audit_integrity_version"] = _INTEGRITY_VERSION
    metadata["_audit_integrity_prev"] = prev_signature
    metadata["_audit_integrity_signature"] = sign(
        canonical(target, metadata, prev_signature)
    )
    target.metadata_json = json.dumps(
        metadata, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def verify_entry(row, sign) -> dict[str, Any]:
    metadata = parse_metadata(row.metadata_json)
    signature = str(metadata.get("_audit_integrity_signature") or "")
    prev_signature = str(metadata.get("_audit_integrity_prev") or "")
    version = metadata.get("_audit_integrity_version")
    if not signature or not prev_signature or version != _INTEGRITY_VERSION:
        return {
            "signed": False,
            "valid": False,
            "signature": signature or None,
            "prev_signature": prev_signature or None,
        }
    expected = sign(canonical(row, metadata, prev_signature))
    return {
        "signed": True,
        "valid": hmac.compare_digest(signature, expected),
        "signature": signature,
        "prev_signature": prev_signature,
    }
