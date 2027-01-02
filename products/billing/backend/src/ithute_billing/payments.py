import hashlib
import hmac
from datetime import timedelta


def verify_webhook_signature(
    raw_body: bytes, signature: str | None, secret: str
) -> bool:
    if not signature or not secret:
        return False
    supplied = signature.strip()
    if supplied.startswith("sha256="):
        supplied = supplied[7:]
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, supplied)


def apply_payment(
    event_type,
    invoice,
    subscription,
    now,
    grace_days,
    invoice_status,
    subscription_status,
):
    """Apply a verified event to records in the caller's transaction."""
    if event_type == "invoice.paid":
        if invoice is None:
            raise ValueError("Invoice not found")
        invoice.status = invoice_status.paid
        invoice.paid_at = now
        if subscription is not None:
            subscription.status = subscription_status.active
            subscription.past_due_since = None
            subscription.grace_ends_at = None
    elif event_type in {"invoice.payment_failed", "invoice.past_due"}:
        if invoice is not None and invoice.status != invoice_status.paid:
            invoice.status = invoice_status.open
        if subscription is None:
            raise ValueError("Subscription not found")
        subscription.status = subscription_status.past_due
        subscription.past_due_since = subscription.past_due_since or now
        subscription.grace_ends_at = now + timedelta(days=grace_days)
    elif event_type == "subscription.canceled":
        if subscription is None:
            raise ValueError("Subscription not found")
        subscription.status = subscription_status.canceled
        subscription.grace_ends_at = None
    elif event_type == "subscription.active":
        if subscription is None:
            raise ValueError("Subscription not found")
        subscription.status = subscription_status.active
        subscription.past_due_since = None
        subscription.grace_ends_at = None
    else:
        raise ValueError(f"Unsupported billing event type: {event_type}")
