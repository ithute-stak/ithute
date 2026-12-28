"""Check cross-product wire compatibility without a mailbox or any delivery."""

import os
from base64 import b64decode
from datetime import date
from uuid import uuid4

from ithute_accounting.integrations.imail import document
from ithute_accounting.sales.models import Allocation, Item, Sale, Settlement
from ithute_imail.business.documents import Document, render, totals


def run():
    endpoint = os.environ["IMAIL_TEST_TOTALS_URL"]
    if endpoint != "http://127.0.0.1:8080":
        raise ValueError("Use the disposable local totals worker")
    common = {"customer_id": uuid4(), "issued": date(2027, 1, 1), "currency": "LSL"}
    for kind in ("quotation", "invoice", "payment"):
        if kind == "payment":
            amount = 100000000001
            doc = Settlement(
                **common,
                kind=kind,
                reference="P1",
                detail="Bank",
                amount_minor=amount,
                allocations=[Allocation(invoice_id=uuid4(), amount_minor=amount)],
            )
            rate = 0
        else:
            amount = 12
            rate = 1500
            doc = Sale(
                **common,
                kind=kind,
                reference="S1",
                deadline=date(2027, 1, 31),
                tax_bps=rate,
                items=[Item(description="Rounding check", quantity=2, unit_minor=5)],
            )
        row = {
            **doc.model_dump(),
            "request": doc.model_dump(mode="json"),
            "customer_name": "Buyer",
            "gross_minor": amount,
            "tax_bps": rate,
        }
        payload = document("Example", row)
        if "customer_id" in payload or "payment_url" in payload:
            raise AssertionError("Unexpected mailbox link")
        parsed = Document.model_validate(payload)
        values = totals(parsed, worker_url=endpoint)
        if values["total"] * 100 != amount:
            raise AssertionError("iMail totals differ from the receivable")
        result = render(
            parsed, "sender@example.test", totals=lambda _, values=values: values
        )
        if not b64decode(result["pdf_base64"]).startswith(b"%PDF"):
            raise AssertionError("Missing PDF")
        print(parsed.kind, "amount and PDF verified")


if __name__ == "__main__":
    run()
