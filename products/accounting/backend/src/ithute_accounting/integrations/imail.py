"""Opt-in document preparation only. No access to mailbox storage or transport."""

from dataclasses import dataclass
from uuid import UUID

from ..access.membership import Scope
from ..persistence.repository import transaction


@dataclass(frozen=True)
class Binding:
    company_id: UUID
    subject: str
    mailbox_id: UUID


def decimal_text(minor: int) -> str:
    return f"{minor // 100}.{minor % 100:02d}"


def document(company: str, row: dict) -> dict:
    """Project only the fields supported by the iMail Business document contract."""
    if row["currency"] not in {"LSL", "ZAR", "USD", "EUR", "GBP"} or len(company) > 100:
        raise ValueError("Unsupported iMail document settings")
    request = row["request"]
    if row["kind"] == "payment":
        remaining = row["gross_minor"]
        items = []
        while remaining and len(items) < 50:
            part = min(remaining, 99999999999)
            items.append(
                {
                    "description": "Payment received",
                    "quantity": 1,
                    "price": decimal_text(part),
                }
            )
            remaining -= part
        if remaining:
            raise ValueError("Receipt exceeds iMail limits")
        kind = "receipt"
        detail = request["detail"]
    elif row["kind"] in ("invoice", "quotation"):
        items = [
            {
                "description": i["description"],
                "quantity": i["quantity"],
                "price": decimal_text(i["unit_minor"]),
            }
            for i in request["items"]
        ]
        kind = row["kind"]
        detail = row["deadline"].isoformat()
    else:
        raise ValueError("Unsupported iMail document kind")
    return {
        "kind": kind,
        "company": company,
        "party": row["customer_name"],
        "issued": row["issued"].isoformat(),
        "reference": row["reference"],
        "detail": detail,
        "currency": row["currency"],
        "items": items,
        "tax": decimal_text(row["tax_bps"]),
    }


class MailDocuments:
    """Bindings come from trusted composition, never from a document request."""

    def __init__(self, url, bindings: tuple[Binding, ...] = ()):
        self._url = url
        self._bindings = frozenset(bindings)

    def prepare(self, scope: Scope, mailbox_id: UUID, document_id: UUID):
        if (
            scope.grant.role == "viewer"
            or Binding(scope.company.id, scope.subject, mailbox_id)
            not in self._bindings
        ):
            raise PermissionError("Mailbox unavailable")
        with transaction(self._url, scope) as books:
            return document(scope.company.name, books.sales.document(document_id))
