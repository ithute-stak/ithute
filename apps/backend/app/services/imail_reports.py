"""Cash receipts, invoiced amounts and balances for one mailbox, in local dates."""
import base64
import calendar
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Literal
from xml.sax.saxutils import escape

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, TableStyle

from app.services import imail_archive as store

BUCKETS = ("Current", "1–30", "31–60", "61–90", "91+")
METRICS = ("Opening", "Invoiced", "Credits", "Net sales", "Cash received", "Reversed", "Closing", *BUCKETS)


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: date
    customer: str | None = Field(default=None, pattern=r"^(customer|invoice):[a-f0-9-]{36}$")
    output: Literal["screen", "pdf", "xlsx"] = "screen"


def identity(item):
    return "customer:" + item["customer_id"] if item.get("customer_id") else "invoice:" + str(item["id"])


def summarize(invoices, start, end, customer_key=None):
    totals, activity, ageing = {}, [], []
    for item in invoices:
        if customer_key and identity(item) != customer_key:
            continue
        currency, reference, customer = item["currency"], item["reference"], item["party"]
        issued = date.fromisoformat(item["issued"])
        events = [(issued, "Invoiced", Decimal(item["total"]), "")]
        for payment in item["payments"]:
            day = datetime.fromisoformat(payment["recorded"]).astimezone(store.LOCAL).date()
            kind = {"payment": "Cash received", "credit": "Credits",
                    "reversal": "Reversed"}[payment.get("kind", "payment")]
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
                activity.append([day.isoformat(), reference, customer, kind, note, currency, change])
        if remaining:
            days = (end - date.fromisoformat(item["due"])).days
            bucket = BUCKETS[0 if days <= 0 else 1 if days <= 30 else 2 if days <= 60 else 3 if days <= 90 else 4]
            totals[currency][bucket] += remaining
            ageing.append([reference, customer, item["due"], bucket, currency, remaining])
    for row in totals.values():
        row["Net sales"] = row["Invoiced"] - row["Credits"]
    activity.sort(key=lambda x: (x[0], x[1]))
    ageing.sort(key=lambda x: (x[2], x[0]))
    return totals, activity, ageing


def pdf(title, subtitle, sections):
    output = BytesIO()
    page = SimpleDocTemplate(output, pagesize=landscape(A4), topMargin=36, bottomMargin=40,
                             leftMargin=40, rightMargin=40, title=title)
    styles = getSampleStyleSheet()
    small = ParagraphStyle("detail", fontName="Helvetica", fontSize=9, leading=12, splitLongWords=True)
    story = [Paragraph(escape(title), styles["Title"]), Paragraph(escape(subtitle), styles["Normal"])]
    heading = ParagraphStyle("section", parent=styles["Heading2"], keepWithNext=True, spaceBefore=8)
    for section, headers, widths, rows in sections:
        story.append(Paragraph(section, heading))
        if not rows:
            story.append(Paragraph("No entries", styles["Normal"]))
            continue
        values = [[f"{v:,.2f}" if isinstance(v, Decimal) else Paragraph(escape(str(v)), small)
                   for v in row] for row in rows]
        table = LongTable([headers, *values], colWidths=widths, repeatRows=1, hAlign="LEFT")
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#12594f")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("ALIGN", (-1, 0), (-1, -1), "RIGHT"),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#eef5f4")]),
        ]))
        story.append(table)

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 9)
        canvas.drawString(40, 20, "iMail   /   Business documents")
        canvas.drawRightString(800, 20, f"Page {doc.page}")

    page.build(story, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()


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
                    cell.number_format = '#,##0.00;[Red](#,##0.00)'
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
                sheet.merge_cells(start_row=number, start_column=1, end_row=number, end_column=len(headers))
        sheet.auto_filter.ref = f"A3:{get_column_letter(len(headers))}{3+len(rows)}"
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def file_result(name, content):
    return {"filename": name, "content": base64.b64encode(content).decode("ascii")}


def generate(db, mailbox, selection):
    start = selection.month.replace(day=1)
    today = store.local_today()
    if start > today:
        raise HTTPException(422, "Select the current month or an earlier month")
    end = min(today, start.replace(day=calendar.monthrange(start.year, start.month)[1]))
    invoices = store.dashboard(db, mailbox)["items"]
    for item in invoices:
        if "issued" not in item:
            item["issued"] = store.read(db, mailbox, item["id"])["data"].issued.isoformat()
    customers = {identity(i): i["party"] + (" · " + i["customer_id"][:8] if i.get("customer_id")
                 else " · " + i["reference"] + " (unlinked)") for i in invoices}
    totals, activity, ageing = summarize(invoices, start, end, selection.customer)
    if selection.output == "screen":
        return dict(start=start, end=end, customers=dict(sorted(customers.items(), key=lambda x: x[1])),
                    totals={code: {k: f"{v:.2f}" for k, v in row.items()} for code, row in totals.items()},
                    activity=[[*r[:-1], f"{r[-1]:.2f}"] for r in activity],
                    ageing=[[*r[:-1], f"{r[-1]:.2f}"] for r in ageing])
    title = "Customer statement" if selection.customer else "Monthly business report"
    subtitle = f"{customers.get(selection.customer, 'All customers')}  |  {start} to {end}  |  UTC+02  |  Tax-inclusive amounts"
    sections = [
        ("Summary", ["Currency", "Measure", "Amount"], [120, 460, 175],
         [[code, k, v] for code, metrics in totals.items() for k, v in metrics.items()]),
        ("Activity", ["Date", "Invoice", "Customer", "Activity", "Reference or reason", "Currency", "Change"],
         [70, 85, 115, 85, 190, 60, 150], activity),
        ("Ageing", ["Invoice", "Customer", "Due", "Days overdue", "Currency", "Outstanding"],
         [115, 180, 90, 110, 75, 155], ageing),
    ]
    renderer = pdf if selection.output == "pdf" else spreadsheet
    return file_result(f"imail-{start:%Y-%m}.{selection.output}", renderer(title, subtitle, sections))


def credit_note(db, mailbox, entry_id, index):
    source = store.read(db, mailbox, entry_id)
    if not source["tracked"]:
        raise HTTPException(404, "Invoice unavailable")
    doc = source["data"]
    invoice = next(x for x in store.dashboard(db, mailbox)["items"] if x["id"] == entry_id)
    entries = invoice["payments"]
    if not 0 <= index < len(entries) or entries[index].get("kind") != "credit":
        raise HTTPException(404, "Credit note unavailable")
    entry = entries[index]
    day = datetime.fromisoformat(entry["recorded"]).astimezone(store.LOCAL).date()
    content = pdf("Credit note", f"{doc.company} · {doc.contact} | {day}", [
        ("Credit applied", ["Reference", "Invoice", "Customer", "Reason", "Currency", "Amount"],
         [100, 100, 135, 190, 65, 150],
         [[entry["receipt"], doc.reference, doc.party, entry["reason"], doc.currency, Decimal(entry["amount"])]])])
    return file_result(f"credit-{doc.reference}-{index+1}.pdf", content)
