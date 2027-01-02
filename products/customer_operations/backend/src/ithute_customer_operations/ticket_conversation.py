"""Local reviewed conversation identities and transitions.

References are stable identifiers, not authorization credentials. Access and
transaction serialization belong to the product's tenant/account boundary.
"""
import hashlib
import json
from uuid import UUID, uuid5

ACTIVE = ("open", "in_progress", "pending_customer")
ACTIONS = ("reply", "resolve", "reopen")


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def role_for(requester, assigned, actor, staff_allowed):
    if requester == actor:
        return "customer"
    if assigned == actor and staff_allowed:
        return "platform"
    return None


def permitted_actions(role, status):
    if status in ACTIVE:
        return ("reply", "resolve") if role == "platform" else ("reply",) if role == "customer" else ()
    if status == "resolved" and role == "customer":
        return ("reopen",)
    return ()


def result_status(role, action):
    if role in ("customer", "platform") and action == "reply":
        return "open" if role == "customer" else "pending_customer"
    if role == "platform" and action == "resolve":
        return "resolved"
    if role == "customer" and action == "reopen":
        return "open"
    raise ValueError("Unsupported conversation action")


def message_identity(ticket: UUID, tenant: UUID, actor: UUID, reference: UUID):
    return uuid5(ticket, f"customer_operations.conversation.v1:{tenant}:{actor}:{reference}")


def audit_identity(message: UUID, role: str, action: str, body: str):
    # Bind immutable receipt contents to an existing audit column, without
    # storing sensitive conversation text in the audit action itself.
    return uuid5(message, "customer_operations.conversation_event.v1:" + _canonical(
        {"role": role, "action": action, "body": body}
    ))


def review_token(ticket, role, actor, revision, messages):
    return hashlib.sha256(_canonical({
        "version": 1, "ticket": ticket, "role": role, "actor": str(actor),
        "revision": revision, "messages": messages,
    }).encode("utf-8")).hexdigest()
