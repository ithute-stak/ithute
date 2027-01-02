from app.services import mail_mdn
from app.services.mail_mdn_attribution import attribute_receipt
from app.services.mail_receipt_evidence import record_unverified_receipt
from app.services.mail_workflows import ingestion


def ingest_unverified_mdn(
    db,
    *,
    mailbox_id,
    raw: bytes,
    sent_message_id: str,
    sent_message_owned: bool,
    expected_recipient: str,
    reported_recipient: str,
):
    return ingestion.ingest_unverified_mdn(
        db,
        attribute_receipt=attribute_receipt,
        record_unverified_receipt=record_unverified_receipt,
        parse_mdn=mail_mdn.parse_mdn,
        mailbox_id=mailbox_id,
        raw=raw,
        sent_message_id=sent_message_id,
        sent_message_owned=sent_message_owned,
        expected_recipient=expected_recipient,
        reported_recipient=reported_recipient,
    )
