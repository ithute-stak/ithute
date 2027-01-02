"""Versioned identity for local, reviewed ticket requests (not a credential).

Existing immutable ticket fields and its creation audit establish the exact
receipt. The requester reference is scoped to tenant and actor, never a bearer
secret or cross-tenant lookup. No new schema or startup mutation is required.
"""
import json
from uuid import UUID, uuid5


def ticket_identity(tenant: UUID, actor: UUID, reference: UUID) -> UUID:
    return uuid5(tenant, f"customer_operations.support_request.v1:{actor}:{reference}")


def reviewed_fields(subject: str, category: str, description: str, priority: str) -> dict:
    return {
        "subject": subject.strip(),
        "category": category.strip().lower(),
        "description": description.strip(),
        "priority": priority,
    }


def creation_identity(ticket: UUID, number: str, fields: dict) -> UUID:
    canonical = json.dumps(
        {"number": number, **fields}, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False,
    )
    return uuid5(ticket, "customer_operations.support_creation.v1:" + canonical)
