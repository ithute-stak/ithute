from app.models.webmail_next import MailReadReceiptEvidence
from app.services.mail_workflows import evidence

ALLOWED_STATUSES = evidence.ALLOWED_STATUSES


def record_unverified_receipt(
    db, *, mailbox_id, original_message_id, recipient, disposition, raw_evidence
):
    return evidence.record_unverified_receipt(
        db,
        MailReadReceiptEvidence=MailReadReceiptEvidence,
        mailbox_id=mailbox_id,
        original_message_id=original_message_id,
        recipient=recipient,
        disposition=disposition,
        raw_evidence=raw_evidence,
    )
