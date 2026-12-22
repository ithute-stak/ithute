"""Ithute Docs. Render an authenticated, single-request business PDF in memory."""
import base64
import io
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Annotated, Literal
from uuid import UUID, uuid4

import httpx
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen.canvas import Canvas

from app.services.engine_runtime import JAVA_WORKER_URL


KINDS = {
    "invoice": ("Invoice", "INV", "Bill to", "Due date", "Amount due"),
    "quotation": ("Quotation", "QTN", "Prepared for", "Valid until", "Quoted total"),
    "receipt": ("Receipt", "RCT", "Received from", "Payment method", "Amount received"),
    "payslip": ("Payslip", "PAY", "Employee", "Pay period", "Net pay"),
    "delivery": ("Delivery note", "DLV", "Deliver to", "Delivery address", "Units delivered"),
}
Money = Annotated[str, StringConstraints(pattern=r"^[0-9]{1,9}(\.[0-9]{1,2})?$")]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100,
                                         pattern=r"^[^\x00-\x1f\x7f]+$")]


class Line(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: Label
    quantity: int = Field(default=1, strict=True, ge=1, le=99999)
    price: Money = "0"
    deduction: bool = False


class Document(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Literal["invoice", "quotation", "receipt", "payslip", "delivery"]
    company: Label
    contact: str = Field(default="", max_length=110, pattern=r"^[^\x00-\x1f\x7f]*$")
    party: Label
    customer_id: UUID | None = None
    payment_url: str = Field(default="", pattern=r"^$|^https://(portal\.)?pay\.ithute\.co\.ls/p/p_[A-Za-z0-9]{12,22}$")
    issued: date
    detail: Label
    reference: str = Field(default="", pattern=r"^[A-Za-z0-9_-]{0,24}$")
    currency: Literal["LSL", "ZAR", "USD", "EUR", "GBP"] = "LSL"
    accent: Literal["jade", "navy", "plum"] = "jade"
    logo: str = Field(default="", max_length=350000)
    notes: str = Field(default="", max_length=400)
    tax: str = Field(default="0", pattern=r"^[0-9]{1,3}(\.[0-9]{1,2})?$")
    items: list[Line] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def validate_document(self):
        if self.payment_url and self.kind != "invoice":
            raise ValueError("Payment links are for invoices only")
        if self.kind in ("quotation", "invoice"):
            deadline = date.fromisoformat(self.detail)
            if deadline < self.issued or self.detail != deadline.isoformat():
                raise ValueError("Invalid deadline")
        if Decimal(self.tax) > 100 or (self.kind in ("payslip", "delivery") and Decimal(self.tax)):
            raise ValueError("Invalid tax")
        if self.kind != "payslip" and any(line.deduction for line in self.items):
            raise ValueError("Only payslips support deductions")
        if self.kind == "delivery" and any(Decimal(line.price) for line in self.items):
            raise ValueError("Delivery notes use quantities only")
        return self


def money(value):
    return f"{value:,.2f}"


def totals(doc):
    gross = deductions = Decimal(0)
    rows = []
    for line in doc.items:
        amount = Decimal(line.price) * line.quantity
        if line.deduction:
            deductions += amount
        else:
            gross += amount
        rows.append(f"{line.quantity}:{line.price}:{int(line.deduction)}")
    tax = (gross * Decimal(doc.tax) / 100).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
    total = gross - deductions + tax
    if total < 0 or (doc.kind == "receipt" and total == 0):
        raise ValueError("Check payment or deductions")
    values = {"gross": gross, "deductions": deductions, "tax": tax, "total": total}
    if doc.kind != "delivery":
        response = httpx.post(JAVA_WORKER_URL + "/v1/documents/totals",
                              data={"tax": doc.tax, "items": ";".join(rows)}, timeout=5)
        response.raise_for_status()
        if response.json() != {key: f"{value:.2f}" for key, value in values.items()}:
            raise RuntimeError("Document totals did not reconcile")
    return values


def logo_image(encoded):
    if not encoded:
        return None
    try:
        with Image.open(io.BytesIO(base64.b64decode(encoded, validate=True)), formats=["PNG", "JPEG"]) as image:
            if image.width > 2048 or image.height > 2048 or getattr(image, "is_animated", False):
                raise ValueError()
            return ImageReader(image.convert("RGBA"))
    except Exception as exc:
        raise ValueError("Invalid logo") from exc


def render(doc, sender):
    title, prefix, party, detail, label = KINDS[doc.kind]
    if "/pay/chk_" in doc.payment_url:
        label = "Invoice total"
    number = doc.reference or f"{prefix}-{doc.issued.year}-{uuid4().hex[:10].upper()}"
    logo = logo_image(doc.logo)
    values = totals(doc)
    delivery = doc.kind == "delivery"
    payroll = doc.kind == "payslip"
    accent = {"jade": "#086452", "navy": "#215495", "plum": "#773962"}[doc.accent]
    ink, muted, tint = "#142d39", "#49606b", "#eff4f6"
    stream = io.BytesIO()
    pdf = Canvas(stream, pagesize=A4, pageCompression=1)
    pdf.setTitle(f"{title} {number}")
    pdf.setAuthor(doc.company)
    width, height = A4
    left, right = 40, width - 40
    normal, bold = "Helvetica", "Helvetica-Bold"

    def box(x, y, w, h, color):
        pdf.setFillColor(color)
        pdf.rect(x, y, w, h, stroke=0, fill=1)

    def text(x, y, value, size=10, font=normal, color=ink, end=False, limit=None):
        if limit:
            size = min(size, size * limit / max(1, pdf.stringWidth(value, font, size)))
        pdf.setFillColor(color)
        pdf.setFont(font, size)
        (pdf.drawRightString if end else pdf.drawString)(x, y, value)

    def lines(value, space, size=10, font=normal):
        # Break unspaced identifiers too, so sender content cannot cover amounts.
        parts = []
        for word in value.split():
            start = 0
            for index in range(len(word)):
                if pdf.stringWidth(word[start:index+1], font, size) > space:
                    parts.append(word[start:index])
                    start = index
            parts.append(word[start:])
        return simpleSplit(" ".join(parts), font, size, space)

    def page(first=False):
        box(0, height-8, width, 8, accent)
        start = left
        if logo:
            pdf.drawImage(logo, left, 740, 62, 60, mask="auto", preserveAspectRatio=True)
            start += 74
        name = lines(doc.company, 350-start, 13, bold)
        for index, part in enumerate(name):
            text(start, 789-index*15, part, 13, bold, accent)
        text(right, 779, title, 24, bold, ink, True)
        text(right, 755, number, 11, bold, accent, True, 190)
        text(right, 737, doc.issued.strftime("%d %b %Y"), 10, normal, muted, True)
        y = min(720, 775-len(name)*15)
        for part in lines(doc.contact, 510, 9):
            text(left, y, part, 9, normal, muted)
            y -= 12
        box(left, 48, right-left, 1, tint)
        text(left, 30, sender, 8, normal, muted, limit=330)
        text(right, 30, f"{number}   /   {pdf.getPageNumber()}", 8, normal, muted, True)
        if first:
            y -= 28
            count = 0
            for x, heading, value in ((left, party, doc.party), (315, detail, doc.detail)):
                text(x, y, heading.upper(), 8, bold, accent)
                parts = lines(value, 230, 11, bold)
                for i, part in enumerate(parts):
                    text(x, y-18-i*14, part, 11, bold)
                count = max(count, len(parts))
            y -= 32 + 14*count
        return y

    def header(y):
        box(left, y-26, right-left, 26, accent)
        for x, heading in [(left+10, "DESCRIPTION"), (right-10 if delivery else 307, "QTY")]:
            text(x, y-17, heading, 8, bold, "#ffffff", x != left+10)
        if not delivery:
            text(404, y-17, "RATE", 8, bold, "#ffffff", True)
            text(right-10, y-17, f"AMOUNT  ({doc.currency})", 8, bold, "#ffffff", True)
        return y-26

    y = header(page(True))
    for idx, item in enumerate(doc.items):
        parts = lines(item.description, 420 if delivery else 213)
        row_height = 18 + len(parts)*13
        if y-row_height < 68:
            pdf.showPage()
            y = header(page())
        if idx % 2 == 0:
            box(left, y-row_height, right-left, row_height, tint)
        for i, part in enumerate(parts):
            text(left+10, y-19-i*13, part)
        text(right-10 if delivery else 307, y-19, str(item.quantity), end=True)
        if not delivery:
            text(404, y-19, money(Decimal(item.price)), 9, end=True)
            amount = Decimal(item.price)*item.quantity
            text(right-10, y-19, money(-amount if item.deduction else amount), 10, bold, end=True, limit=130)
        y -= row_height

    if y < 185:
        pdf.showPage()
        y = page()
    y -= 24
    if not delivery:
        for caption, value in [
            ("Gross pay" if payroll else "Subtotal", values["gross"]),
            ("Deductions" if payroll else f"Tax ({doc.tax}%)", values["deductions" if payroll else "tax"]),
        ]:
            text(318, y, caption, 10, normal, muted)
            text(right-10, y, money(value), end=True)
            y -= 19
    box(283, y-20, right-283, 34, ink)
    text(294, y-7, label, 10, bold, "#ffffff")
    result = str(sum(item.quantity for item in doc.items)) if delivery else f"{doc.currency} {money(values['total'])}"
    text(right-10, y-7, result, 12, bold, "#ffffff", True, 150)
    y -= 50
    if delivery:
        text(left, y, "Received by  ________________________      Signature  ___________________      Date  __________")
        y -= 30
    if doc.payment_url:
        if y < 108:
            pdf.showPage()
            y = page()
        box(left, y-11, 143, 29, accent)
        text(left+10, y, "Pay online with iPay", 11, bold, "#ffffff")
        text(left+155, y, doc.payment_url, 8, normal, muted, limit=350)
        pdf.linkURL(doc.payment_url, (left, y-11, right, y+18), relative=0)
        y -= 37
    if doc.notes:
        notes = lines(doc.notes, 505)
        if y - 15 - len(notes)*13 < 60:
            pdf.showPage()
            y = page()
        text(left, y, "NOTES", 8, bold, accent)
        for index, part in enumerate(notes):
            text(left, y-17-13*index, part)
    pdf.save()
    return {"number": number, "filename": f"{prefix}-{number}.pdf" if doc.reference else f"{number}.pdf",
            "summary": f"{label}  {result}", "pdf_base64": base64.b64encode(stream.getvalue()).decode()}
