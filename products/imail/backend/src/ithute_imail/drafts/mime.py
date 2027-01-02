import base64
from email import policy
from email.parser import BytesParser


def _draft_invoice_metadata(part, item):
    # Fold the opaque ticket into short words in Drafts only. Outbound MIME
    # is rebuilt from the PDF bytes and never includes these private fields.
    token = item.get("invoice_ticket")
    if token:
        part["X-iMail-Invoice"] = " ".join(
            token[i : i + 60] for i in range(0, len(token), 60)
        )
        if item.get("invoice_id"):
            part["X-iMail-Document"] = str(item["invoice_id"])
            part["X-iMail-Revision"] = str(item["invoice_revision"])


def _read_draft_invoice(part):
    token = "".join(str(part.get("X-iMail-Invoice", "")).split())
    if not token:
        return {}
    metadata = {"invoice_ticket": token}
    if part.get("X-iMail-Document"):
        metadata.update(
            invoice_id=str(part["X-iMail-Document"]),
            invoice_revision=int(part["X-iMail-Revision"]),
        )
    return metadata


def _draft_pdf(filename: str, payload: bytes, declared: str) -> bool:
    """Recognize PDF drafts, including older generic parts, without trusting a suffix alone."""
    kind = declared.partition(";")[0].strip().lower()
    candidate = kind == "application/pdf" or (
        kind in ("", "application/octet-stream") and filename.lower().endswith(".pdf")
    )
    return candidate and payload.startswith(b"%PDF-") and b"%%EOF" in payload[-1024:]


def _editable_draft(raw: bytes, message_id: str) -> dict:
    """Accept only MIME parts the composer can reproduce without dropping content."""
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    if not message_id or str(msg.get("Message-ID") or "") != message_id:
        raise ValueError("The selected draft changed")
    result = {"subject": str(msg.get("Subject", "")), "attachments": []}
    for field in ("to", "cc", "bcc"):
        recipients = []
        for header in msg.get_all(field, []):
            if header.defects:
                raise ValueError("Invalid draft recipients")
            recipients.extend(item.addr_spec for item in header.addresses)
        result[field] = recipients
    total = 0
    for part in msg.walk():
        kind = part.get_content_type()
        if part.defects:
            raise ValueError("Malformed draft")
        if kind in ("multipart/mixed", "multipart/alternative") and part.is_multipart():
            continue
        if part.is_multipart() or part.get_content_disposition() == "inline":
            raise ValueError("Unsupported embedded content")
        if part.get_content_disposition() == "attachment":
            name = part.get_filename()
            data = part.get_payload(decode=True)
            total += len(data or b"")
            if (
                not name
                or len(name) > 255
                or not data
                or part.defects
                or len(result["attachments"]) >= 20
                or total > 15 * 1024 * 1024
            ):
                raise ValueError("Unsupported attachment")
            result["attachments"].append(
                {
                    **_read_draft_invoice(part),
                    **(
                        {"content_type": "application/pdf"}
                        if _draft_pdf(name, data, kind)
                        else {}
                    ),
                    "filename": name,
                    "content_b64": base64.b64encode(data).decode("ascii"),
                }
            )
            continue
        key = {"text/plain": "body_text", "text/html": "body_html"}.get(kind)
        if not key or key in result or part.get_filename():
            raise ValueError("Unsupported draft part")
        try:
            content = part.get_content(errors="strict")
        except LookupError as exc:
            raise ValueError("Invalid character encoding") from exc
        if part.defects:
            raise ValueError("Invalid body")
        normalized = content.replace("\r\n", "\n")
        result[key] = (
            normalized
            if key == "body_text" and msg.get("X-iMail-Trailing-Newline") == "yes"
            else normalized.removesuffix("\n")
        )
    if "body_text" not in result:
        raise ValueError("Missing text alternative")
    result.setdefault("body_html", "")
    return result
