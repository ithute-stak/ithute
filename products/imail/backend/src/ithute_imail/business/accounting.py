"""Mailbox accounting. Orders are commitments. Bills accrue costs, payments move cash."""

import calendar
import json
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import (
    Column,
    ForeignKey,
    Index,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    select,
)
from sqlalchemy.exc import IntegrityError

from .documents import Label, Money


def register_tables(metadata):
    entries = Table(
        "imail_accounting",
        metadata,
        Column("id", Uuid, primary_key=True),
        Column(
            "mailbox_id",
            Uuid,
            ForeignKey("mailboxes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("reference_key", String(64), nullable=False),
        Column("parent_id", Uuid, ForeignKey("imail_accounting.id")),
        Column("payload", Text, nullable=False),
        UniqueConstraint(
            "mailbox_id", "reference_key", name="uq_imail_accounting_reference"
        ),
        Index("ix_imail_accounting_parent", "mailbox_id", "parent_id"),
    )
    return entries


NAMES = {
    "order": "Purchase order",
    "bill": "Supplier bill",
    "payment": "Supplier payment",
    "expense": "Paid expense",
    "income": "Other income",
    "cancel": "Cancelled order",
    "reverse": "Correction",
}
ZERO = Decimal("0.00")


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Literal["order", "bill", "payment", "expense", "income", "cancel", "reverse"]
    reference: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._/-]{0,39}$")
    description: Label
    day: date
    currency: Literal["LSL", "ZAR", "USD", "EUR", "GBP"]
    amount: Money
    supplier: UUID | None = None
    parent: UUID | None = None
    due: date | None = None


class Period(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: date
    output: Literal["screen", "pdf", "xlsx"] = "screen"


@dataclass(frozen=True)
class MailboxAccounting:
    entries: Table
    decrypt_secret: Callable
    encrypt_secret: Callable
    hash_token: Callable
    reports: Any
    store: Any

    def unpack(self, row):
        return dict(json.loads(self.decrypt_secret(row.payload)), id=str(row.id))

    def owned(self, mailbox):
        return select(self.entries.c.id, self.entries.c.payload).where(
            self.entries.c.mailbox_id == mailbox
        )

    def post(self, db, mailbox, entry):
        kind, amount = entry.kind, Decimal(entry.amount)
        if entry.day > self.store.local_today() or amount <= 0:
            raise HTTPException(
                422, "Use a positive amount and a date no later than today"
            )
        if entry.due and (entry.due < entry.day or kind not in ("order", "bill")):
            raise HTTPException(422, "Check the due date")
        data = entry.model_dump(mode="json")
        data["amount"] = f"{amount:.2f}"
        if entry.parent:
            if kind not in ("bill", "payment", "cancel", "reverse") or entry.supplier:
                raise HTTPException(422, "Invalid linked entry")
            # Serialize payments, conversions and corrections for this specific record.
            row = db.execute(
                self.owned(mailbox)
                .where(self.entries.c.id == entry.parent)
                .with_for_update()
            ).one_or_none()
            if not row:
                raise HTTPException(404, "Record unavailable")
            parent = self.unpack(row)
            related = [
                self.unpack(r)
                for r in db.execute(
                    self.owned(mailbox).where(self.entries.c.parent_id == entry.parent)
                )
            ]
            allowed = {
                "bill": ("order",),
                "cancel": ("order",),
                "payment": ("bill",),
                "reverse": ("expense", "income", "payment", "bill"),
            }
            if (
                parent["kind"] not in allowed[kind]
                or entry.currency != parent["currency"]
            ):
                raise HTTPException(422, "Check the type and currency")
            if data["day"] < parent["day"] or any(
                x["day"] > data["day"] for x in related
            ):
                raise HTTPException(422, "Date precedes the original or a later entry")
            if kind == "payment" or (kind == "reverse" and parent["kind"] == "bill"):
                if any(x["kind"] == "reverse" for x in related):
                    raise HTTPException(409, "Bill reversed")
                reversals = (
                    [
                        self.unpack(r)
                        for r in db.execute(
                            self.owned(mailbox).where(
                                self.entries.c.parent_id.in_(
                                    [UUID(x["id"]) for x in related]
                                )
                            )
                        )
                    ]
                    if related
                    else []
                )
                if any(x["day"] > data["day"] for x in reversals):
                    raise HTTPException(422, "Date precedes a payment reversal")
                paid = sum(Decimal(x["amount"]) for x in related) - sum(
                    Decimal(x["amount"]) for x in reversals
                )
                if kind == "reverse" and (paid or amount != Decimal(parent["amount"])):
                    raise HTTPException(
                        409, "Reverse payments before correcting the full bill"
                    )
                if kind == "payment" and amount + paid > Decimal(parent["amount"]):
                    raise HTTPException(409, "Payment exceeds balance")
            else:
                if related or amount != Decimal(parent["amount"]):
                    raise HTTPException(409, "Already processed or amount differs")
            data.update(
                supplier=parent["supplier"],
                name=parent.get("name"),
                linked=parent["reference"],
                original=parent["kind"],
            )
        elif kind in ("payment", "cancel", "reverse"):
            raise HTTPException(422, "Select an original entry")
        elif kind in ("order", "bill"):
            if not entry.supplier:
                raise HTTPException(422, "Select a saved supplier")
            supplier = self.store.read(db, mailbox, entry.supplier)["data"]
            if getattr(supplier, "category", None) != "supplier":
                raise HTTPException(422, "Select a saved supplier")
            data["name"] = supplier.name
        elif entry.supplier:
            raise HTTPException(422, "Use a bill for a supplier")
        record_id = uuid4()
        try:
            db.execute(
                self.entries.insert().values(
                    id=record_id,
                    mailbox_id=mailbox,
                    parent_id=entry.parent,
                    payload=self.encrypt_secret(json.dumps(data)),
                    reference_key=self.hash_token(
                        f"{mailbox}:accounts:{entry.reference.upper()}"
                    ),
                )
            )
            self.store.log_event(
                db, mailbox, NAMES[kind] + " · " + entry.reference, record_id, 1
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(409, "Reference already recorded") from exc
        return {"id": record_id}

    def summarize(self, invoices, records, start, end):
        sales, _, _ = self.reports.summarize(invoices, start, end)
        totals = defaultdict(lambda: defaultdict(lambda: ZERO))
        for code, numbers in sales.items():
            t = totals[code]
            t["Net invoiced sales"] = numbers["Net sales"]
            t["Invoice cash net of reversals"] = (
                numbers["Cash received"] - numbers["Reversed"]
            )
            t["Receivables"] = numbers["Closing"]
        rows = [dict(x) for x in records if x["day"] <= end.isoformat()]
        by_id = {x["id"]: x for x in rows}
        suppliers = {}
        for x in rows:
            if x["kind"] in ("bill", "order"):
                x["balance"] = Decimal(x["amount"])
                x["status"] = "Open"
            if x["kind"] == "payment":
                x["status"] = "Recorded"
        for x in rows:
            code, kind = x["currency"], x["kind"]
            t = totals[code]
            value = Decimal(x["amount"])
            parent = by_id.get(x.get("parent"))
            if kind == "reverse":
                parent["status"] = "Reversed"
                value = -value
                kind = parent["kind"]
            if kind == "payment":
                bill = by_id[(parent if x["kind"] == "reverse" else x)["parent"]]
                bill["balance"] -= value

            elif kind in ("bill", "cancel") and parent and x["kind"] != "reverse":
                parent.update(
                    balance=ZERO, status="Billed" if kind == "bill" else "Cancelled"
                )
            if x["day"] >= start.isoformat() and kind in (
                "income",
                "expense",
                "bill",
                "payment",
            ):
                t[
                    {
                        "income": "Other cash income",
                        "expense": "Paid expenses",
                        "bill": "Bills incurred",
                        "payment": "Supplier payments",
                    }[kind]
                ] += value
        for x in rows:
            if x["kind"] not in ("bill", "order"):
                continue
            x["reversible"] = (
                x["kind"] == "bill"
                and x["balance"] == Decimal(x["amount"])
                and x["status"] == "Open"
            )
            if x["status"] == "Reversed":
                x["balance"] = ZERO
            if x["status"] == "Open" and not x["balance"]:
                x["status"] = "Paid"
            elif x["balance"] and x["due"] and x["due"] < end.isoformat():
                x["status"] = "Overdue"
            if x["balance"]:
                code = x["currency"]
                key = (x["supplier"], code)
                bucket = suppliers.setdefault(
                    key,
                    dict(
                        name=x["name"],
                        supplier=x["supplier"],
                        currency=code,
                        orders=ZERO,
                        payable=ZERO,
                    ),
                )
                field = "orders" if x["kind"] == "order" else "payable"
                bucket[field] += x["balance"]
                totals[code]["Open orders" if field == "orders" else "Payables"] += x[
                    "balance"
                ]
            x["balance"] = f"{x['balance']:.2f}"
        result = {}
        for code, t in sorted(totals.items()):
            t["Operating income"] = t["Net invoiced sales"] + t["Other cash income"]
            t["Operating costs"] = t["Paid expenses"] + t["Bills incurred"]
            t["Profit or loss"] = t["Operating income"] - t["Operating costs"]
            t["Net cash flow"] = (
                t["Invoice cash net of reversals"]
                + t["Other cash income"]
                - t["Paid expenses"]
                - t["Supplier payments"]
            )
            for metric in ("Receivables", "Payables", "Open orders"):
                t.setdefault(metric, ZERO)
            result[code] = {k: f"{v:.2f}" for k, v in t.items()}
        visible = [
            x
            for x in rows
            if x["day"] >= start.isoformat()
            or (x["kind"] in ("order", "bill") and Decimal(x["balance"]))
        ]
        visible.sort(key=lambda x: (x["day"], x["reference"]), reverse=True)
        return dict(
            totals=result,
            items=visible,
            suppliers=[
                dict(v, orders=f"{v['orders']:.2f}", payable=f"{v['payable']:.2f}")
                for v in suppliers.values()
            ],
        )

    def generate(self, db, mailbox, period):
        start = period.month.replace(day=1)
        today = self.store.local_today()
        if start > today:
            raise HTTPException(422, "Select an existing month")
        end = min(
            today, start.replace(day=calendar.monthrange(start.year, start.month)[1])
        )
        invoices = self.store.dashboard(db, mailbox)["items"]
        for x in invoices:
            if "issued" not in x:
                x["issued"] = self.store.read(db, mailbox, x["id"])[
                    "data"
                ].issued.isoformat()
        result = self.summarize(
            invoices,
            [self.unpack(r) for r in db.execute(self.owned(mailbox))],
            start,
            end,
        )
        if period.output == "screen":
            return dict(result, start=start, end=end)
        sections = [
            (
                "Operating summary",
                ["Currency", "Measure", "Amount"],
                [110, 450, 180],
                [
                    [code, label, Decimal(value)]
                    for code, data in result["totals"].items()
                    for label, value in data.items()
                ],
            ),
            (
                "Supplier balances",
                ["Supplier", "Currency", "Open orders", "Payable"],
                [345, 90, 150, 150],
                [
                    [
                        s["name"],
                        s["currency"],
                        Decimal(s["orders"]),
                        Decimal(s["payable"]),
                    ]
                    for s in result["suppliers"]
                ],
            ),
            (
                "Entries and open items",
                ["Date", "Type", "Reference", "Details", "Currency", "Amount"],
                [75, 105, 110, 240, 65, 145],
                [
                    [
                        x["day"],
                        NAMES[x["kind"]],
                        x["reference"],
                        " | ".join(
                            filter(
                                None,
                                [
                                    x.get("name"),
                                    x["description"],
                                    "Against " + x["linked"]
                                    if x.get("linked")
                                    else None,
                                    x.get("status"),
                                    "Due " + x["due"] if x.get("due") else None,
                                    "Remaining " + x["balance"]
                                    if "balance" in x
                                    else None,
                                ],
                            )
                        ),
                        x["currency"],
                        Decimal(x["amount"]),
                    ]
                    for x in result["items"]
                ],
            ),
        ]
        render = (
            self.reports.pdf if period.output == "pdf" else self.reports.spreadsheet
        )
        return self.reports.file_result(
            f"accounts-{start:%Y-%m}.{period.output}",
            render(
                "Business accounts",
                f"{start} to {end} | Tax-inclusive management estimates | UTC+02",
                sections,
            ),
        )

    def purchase_order(self, db, mailbox, key):
        row = db.execute(
            self.owned(mailbox).where(self.entries.c.id == key)
        ).one_or_none()
        if not row or (x := self.unpack(row))["kind"] != "order":
            raise HTTPException(404, "Order unavailable")
        if db.scalar(
            select(self.entries.c.id).where(
                self.entries.c.mailbox_id == mailbox, self.entries.c.parent_id == key
            )
        ):
            raise HTTPException(409, "Order closed")
        buyer = db.scalar(
            select(self.store.Mailbox.address).where(self.store.Mailbox.id == mailbox)
        )
        pdf = self.reports.pdf(
            "Purchase order",
            f"{x['reference']} | {x['day']} | Buyer {buyer}",
            [
                (
                    "Order details",
                    ["Supplier", "Description", "Due", "Currency", "Amount"],
                    [160, 270, 95, 75, 140],
                    [
                        [
                            x["name"],
                            x["description"],
                            x["due"] or "-",
                            x["currency"],
                            Decimal(x["amount"]),
                        ]
                    ],
                )
            ],
        )
        return self.reports.file_result("purchase-order-" + str(key) + ".pdf", pdf)
