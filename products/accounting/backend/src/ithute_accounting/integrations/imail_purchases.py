"""Prepare iMail Business entries without creating a second ledger or dispatching mail."""

from dataclasses import dataclass
from uuid import UUID

from ..access.membership import Scope
from ..persistence.repository import transaction
from .imail import Binding, decimal_text


@dataclass(frozen=True)
class SupplierLink:
    access: Binding
    supplier_id: UUID
    mailbox_supplier_id: UUID


def purchase_entry(row: dict, supplier: UUID, parent: UUID | None = None) -> dict:
    kind = row["kind"]
    if kind not in ("order", "bill", "expense"):
        raise ValueError("Unsupported purchase document")
    if (
        row["currency"] not in {"LSL", "ZAR", "USD", "EUR", "GBP"}
        or row["gross_minor"] > 99999999999
    ):
        raise ValueError("Unsupported iMail amount or currency")
    if (row["order_id"] is None) != (parent is None):
        raise ValueError("Order mapping required for a converted bill only")
    items = row["request"]["items"]
    result = {
        "kind": kind,
        "reference": row["reference"],
        "currency": row["currency"],
        "day": row["issued"].isoformat(),
        "amount": decimal_text(row["gross_minor"]),
        "description": items[0]["description"]
        if len(items) == 1
        else f"{len(items)} items - {row['reference']}",
    }
    if kind != "expense":
        result["due"] = row["deadline"].isoformat()
        if parent is None:
            result["supplier"] = str(supplier)
        else:
            result["parent"] = str(parent)
    return result


class MailPurchases:
    """Trusted composition supplies explicit mailbox, supplier and order mappings."""

    def __init__(
        self,
        url,
        links: tuple[SupplierLink, ...] = (),
        orders: dict[tuple[SupplierLink, UUID], UUID] | None = None,
    ):
        self._url = url
        self._links = {}
        for link in links:
            key = (link.access, link.supplier_id)
            if key in self._links:
                raise ValueError("Ambiguous supplier mapping")
            self._links[key] = link
        self._orders = dict(orders or {})

    def prepare(self, scope: Scope, mailbox_id: UUID, document_id: UUID):
        access = Binding(scope.company.id, scope.subject, mailbox_id)
        if scope.grant.role == "viewer" or not any(
            binding == access for binding, _ in self._links
        ):
            raise PermissionError("Mailbox unavailable")
        with transaction(self._url, scope) as books:
            row = books.purchases.document(document_id)
            link = self._links.get((access, row["supplier_id"]))
            if not link:
                raise PermissionError("Supplier unavailable")
            parent = (
                self._orders.get((link, row["order_id"])) if row["order_id"] else None
            )
            return purchase_entry(row, link.mailbox_supplier_id, parent)
