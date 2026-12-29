"""Cash receipts, invoiced amounts and balances for one mailbox, in local dates."""

import base64
import calendar
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .archive import LOCAL
from .pdf import BusinessPDF

BUCKETS = ("Current", "1–30", "31–60", "61–90", "91+")
METRICS = (
    "Opening",
    "Invoiced",
    "Credits",
    "Net sales",
    "Cash received",
    "Reversed",
    "Closing",
    *BUCKETS,
)


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: date
    customer: str | None = Field(
        default=None, pattern=r"^(customer|invoice):[a-f0-9-]{36}$"
    )
    output: Literal["screen", "pdf", "xlsx"] = "screen"


def identity(item):
    return (
        "customer:" + item["customer_id"]
        if item.get("customer_id")
        else "invoice:" + str(item["id"])
    )


def summarize(invoices, start, end, customer_key=None):
    totals, activity, ageing = {}, [], []
    for item in invoices:
        if customer_key and identity(item) != customer_key:
            continue
        currency, reference, customer = (
            item["currency"],
            item["reference"],
            item["party"],
        )
        issued = date.fromisoformat(item["issued"])
        events = [(issued, "Invoiced", Decimal(item["total"]), "")]
        for payment in item["payments"]:
            day = datetime.fromisoformat(payment["recorded"]).astimezone(LOCAL).date()
            kind = {
                "payment": "Cash received",
                "credit": "Credits",
                "reversal": "Reversed",
            }[payment.get("kind", "payment")]
            note = payment.get("reverses", payment["receipt"])
            if payment.get("reason"):
                note += " · " + payment["reason"]
            events.append((day, kind, -Decimal(payment["amount"]), note))
        remaining = Decimal(0)
        for day, kind, change, note in events:
            if day > end:
                continue
            row = totals.setdefault(currency, dict.fromkeys(METRICS, Decimal(0)))
            remaining += change
            row["Closing"] += change
            if day < start:
                row["Opening"] += change
            else:
                row[kind] += abs(change)
                activity.append(
                    [day.isoformat(), reference, customer, kind, note, currency, change]
                )
        if remaining:
            days = (end - date.fromisoformat(item["due"])).days
            bucket = BUCKETS[
                0
                if days <= 0
                else 1
                if days <= 30
                else 2
                if days <= 60
                else 3
                if days <= 90
                else 4
            ]
            totals[currency][bucket] += remaining
            ageing.append(
                [reference, customer, item["due"], bucket, currency, remaining]
            )
    for row in totals.values():
        row["Net sales"] = row["Invoiced"] - row["Credits"]
    activity.sort(key=lambda x: (x[0], x[1]))
    ageing.sort(key=lambda x: (x[2], x[0]))
    return totals, activity, ageing


def pdf(title, subtitle, sections):
    page = BusinessPDF(title, landscape=True)
    green = "#12594f"

    def start():
        page.text(40, 550, title, 19, True, green)
        y = 530
        for line in page.lines(subtitle, 755, 10):
            page.text(40, y, line)
            y -= 13
        page.text(40, 20, "iMail   /   Business documents", 9)
        page.text(800, 20, f"Page {page.page}", 9, end=True)
        return y - 10

    def row_at(y, cells, widths, height, background, header=False):
        page.box(40, y - height, sum(widths), height, background)
        x = 40
        for i, (cell, width) in enumerate(zip(cells, widths)):
            right = i == len(widths) - 1
            for j, part in enumerate(cell):
                page.text(
                    x + width - 6 if right else x + 6,
                    y - 13 - j * 12,
                    part,
                    9,
                    header,
                    "#ffffff" if header else "#142d39",
                    right,
                    width - 12,
                )
            x += width
        return y - height

    y = start()
    for section, headers, widths, rows in sections:
        heading = [[h] for h in headers]
        if not rows:
            if y < 94:
                page.next_page()
                y = start()
            page.text(40, y - 14, section, 13, True, green)
            page.text(40, y - 32, "No entries")
            y -= 48
            continue
        for index, row in enumerate(rows):
            cells = [
                [f"{v:,.2f}"]
                if isinstance(v, Decimal)
                else page.lines(str(v), width - 12, 9)
                for v, width in zip(row, widths)
            ]
            height = 8 + 12 * max(1, max(map(len, cells)))
            new_page = y - height - (44 if index == 0 else 0) < 40
            if new_page:
                page.next_page()
                y = start()
            if index == 0 or new_page:
                page.text(40, y - 14, section, 13, True, green)
                y = row_at(y - 22, heading, widths, 22, green, True)
            y = row_at(y, cells, widths, height, "#eef5f4" if index % 2 else "#ffffff")
        y -= 10
    return page.finish()


def spreadsheet(title, subtitle, sections):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    book = Workbook()
    book.remove(book.active)
    for section, headers, widths, rows in sections:
        sheet = book.create_sheet(section)
        sheet.freeze_panes = "A4"
        for idx, width in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(idx)].width = max(16, width / 5)
        for number, row in enumerate([[title], [subtitle], headers, *rows], 1):
            for col, value in enumerate(row, 1):
                cell = sheet.cell(number, col)
                if isinstance(value, Decimal) and len(value.as_tuple().digits) <= 15:
                    cell.value = value
                    cell.number_format = "#,##0.00;[Red](#,##0.00)"
                else:
                    # Treat all user-provided labels as literal text, including leading '='.
                    cell.value = str(value)
                    cell.data_type = "s"
                if number == 3:
                    cell.fill = PatternFill("solid", fgColor="12594F")
                    cell.font = Font(bold=True, color="FFFFFF")
                elif number > 3:
                    cell.alignment = Alignment(wrap_text=True, vertical="top")
            if number <= 2:
                sheet.merge_cells(
                    start_row=number,
                    start_column=1,
                    end_row=number,
                    end_column=len(headers),
                )
        sheet.auto_filter.ref = f"A3:{get_column_letter(len(headers))}{3 + len(rows)}"
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def file_result(name, content):
    return {"filename": name, "content": base64.b64encode(content).decode("ascii")}


@dataclass(frozen=True)
class Reports:
    store: Any

    def generate(self, db, mailbox, selection):
        start = selection.month.replace(day=1)
        today = self.store.local_today()
        if start > today:
            raise HTTPException(422, "Select the current month or an earlier month")
        end = min(
            today, start.replace(day=calendar.monthrange(start.year, start.month)[1])
        )
        invoices = self.store.dashboard(db, mailbox)["items"]
        for item in invoices:
            if "issued" not in item:
                item["issued"] = self.store.read(db, mailbox, item["id"])[
                    "data"
                ].issued.isoformat()
        customers = {
            identity(i): i["party"]
            + (
                " · " + i["customer_id"][:8]
                if i.get("customer_id")
                else " · " + i["reference"] + " (unlinked)"
            )
            for i in invoices
        }
        totals, activity, ageing = summarize(invoices, start, end, selection.customer)
        if selection.output == "screen":
            return dict(
                start=start,
                end=end,
                customers=dict(sorted(customers.items(), key=lambda x: x[1])),
                totals={
                    code: {k: f"{v:.2f}" for k, v in row.items()}
                    for code, row in totals.items()
                },
                activity=[[*r[:-1], f"{r[-1]:.2f}"] for r in activity],
                ageing=[[*r[:-1], f"{r[-1]:.2f}"] for r in ageing],
            )
        title = (
            "Customer statement" if selection.customer else "Monthly business report"
        )
        subtitle = f"{customers.get(selection.customer, 'All customers')}  |  {start} to {end}  |  UTC+02  |  Tax-inclusive amounts"
        sections = [
            (
                "Summary",
                ["Currency", "Measure", "Amount"],
                [120, 460, 175],
                [
                    [code, k, v]
                    for code, metrics in totals.items()
                    for k, v in metrics.items()
                ],
            ),
            (
                "Activity",
                [
                    "Date",
                    "Invoice",
                    "Customer",
                    "Activity",
                    "Reference or reason",
                    "Currency",
                    "Change",
                ],
                [70, 85, 115, 85, 190, 60, 150],
                activity,
            ),
            (
                "Ageing",
                [
                    "Invoice",
                    "Customer",
                    "Due",
                    "Days overdue",
                    "Currency",
                    "Outstanding",
                ],
                [115, 180, 90, 110, 75, 155],
                ageing,
            ),
        ]
        renderer = pdf if selection.output == "pdf" else spreadsheet
        return file_result(
            f"imail-{start:%Y-%m}.{selection.output}",
            renderer(title, subtitle, sections),
        )

    def credit_note(self, db, mailbox, entry_id, index):
        source = self.store.read(db, mailbox, entry_id)
        if not source["tracked"]:
            raise HTTPException(404, "Invoice unavailable")
        doc = source["data"]
        invoice = next(
            x for x in self.store.dashboard(db, mailbox)["items"] if x["id"] == entry_id
        )
        entries = invoice["payments"]
        if not 0 <= index < len(entries) or entries[index].get("kind") != "credit":
            raise HTTPException(404, "Credit note unavailable")
        entry = entries[index]
        day = datetime.fromisoformat(entry["recorded"]).astimezone(LOCAL).date()
        content = pdf(
            "Credit note",
            f"{doc.company} · {doc.contact} | {day}",
            [
                (
                    "Credit applied",
                    [
                        "Reference",
                        "Invoice",
                        "Customer",
                        "Reason",
                        "Currency",
                        "Amount",
                    ],
                    [100, 100, 135, 190, 65, 150],
                    [
                        [
                            entry["receipt"],
                            doc.reference,
                            doc.party,
                            entry["reason"],
                            doc.currency,
                            Decimal(entry["amount"]),
                        ]
                    ],
                )
            ],
        )
        return file_result(f"credit-{doc.reference}-{index + 1}.pdf", content)
