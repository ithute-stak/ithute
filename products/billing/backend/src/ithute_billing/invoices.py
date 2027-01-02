import json


def invoice_out(invoice) -> dict:
    try:
        usage_breakdown = json.loads(invoice.usage_breakdown_json or "{}")
    except (TypeError, json.JSONDecodeError):
        usage_breakdown = {}
    return {
        "id": str(invoice.id),
        "tenant_id": str(invoice.tenant_id),
        "subscription_id": str(invoice.subscription_id)
        if invoice.subscription_id
        else None,
        "usage_snapshot_id": str(invoice.usage_snapshot_id)
        if invoice.usage_snapshot_id
        else None,
        "invoice_number": invoice.invoice_number,
        "currency": invoice.currency,
        "base_amount_minor": invoice.base_amount_minor,
        "overage_amount_minor": invoice.overage_amount_minor,
        "usage_breakdown": usage_breakdown,
        "subtotal_minor": invoice.subtotal_minor,
        "total_minor": invoice.total_minor,
        "status": invoice.status.value,
        "period_start": invoice.period_start.isoformat()
        if invoice.period_start
        else None,
        "period_end": invoice.period_end.isoformat() if invoice.period_end else None,
        "due_at": invoice.due_at.isoformat() if invoice.due_at else None,
        "paid_at": invoice.paid_at.isoformat() if invoice.paid_at else None,
        "finalized_at": invoice.finalized_at.isoformat()
        if invoice.finalized_at
        else None,
        "provider_invoice_id": invoice.provider_invoice_id,
        "created_at": invoice.created_at.isoformat() if invoice.created_at else None,
    }
