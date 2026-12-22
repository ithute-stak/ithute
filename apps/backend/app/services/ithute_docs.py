"""Ithute Docs. Render an authenticated, single-request business PDF in memory."""
import base64
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Annotated, Literal
from uuid import UUID, uuid4

import httpx
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from app.services.imail_pdf import BusinessPDF, logo_image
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
    layout: Literal["classic", "banner", "minimal"] = "classic"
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
    pdf = BusinessPDF(f"{title} {number}", doc.company)
    width, height = pdf.width, pdf.height
    left, right = 40, width - 40
    normal, bold = False, True
    box, text, lines = pdf.box, pdf.text, pdf.lines

    def page(first=False):
        banner = doc.layout == "banner"
        if doc.layout == "classic":
            box(0, height-8, width, 8, accent)
        elif banner:
            box(0, 727, width, height-727, accent)
        else:
            box(left, 730, right-left, 1, accent)
        start = left
        if logo:
            if banner:
                box(left-4, 736, 70, 68, "#ffffff")
            pdf.logo(logo, left, 740, 62, 60)
            start += 74
        name = lines(doc.company, 350-start, 13, bold)
        if banner and len(name) > 4:
            box(0, 727-(len(name)-4)*15, width, (len(name)-4)*15+1, accent)
        brand = "#ffffff" if banner else accent
        for index, part in enumerate(name):
            text(start, 789-index*15, part, 13, bold, brand)
        text(right, 779, title, 24, bold, "#ffffff" if banner else ink, True, 190)
        text(right, 755, number, 11, bold, brand, True, 190)
        text(right, 737, doc.issued.strftime("%d %b %Y"), 10, normal, "#ffffff" if banner else muted, True)
        y = min(710 if banner else 716, 770-len(name)*15)
        for part in lines(doc.contact, 510, 9):
            text(left, y, part, 9, normal, muted)
            y -= 12
        box(left, 48, right-left, 1, tint)
        text(left, 30, sender, 8, normal, muted, limit=330)
        text(right, 30, f"{number}   /   {pdf.page}", 8, normal, muted, True)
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
        label_color = "#ffffff"
        if doc.layout == "minimal":
            label_color = ink
            box(left, y-26, right-left, 1, accent)
        else:
            box(left, y-26, right-left, 26, accent)
        for x, heading in [(left+10, "DESCRIPTION"), (right-10 if delivery else 307, "QTY")]:
            text(x, y-17, heading, 8, bold, label_color, x != left+10)
        if not delivery:
            text(404, y-17, "RATE", 8, bold, label_color, True)
            text(right-10, y-17, f"AMOUNT  ({doc.currency})", 8, bold, label_color, True)
        return y-26

    y = header(page(True))
    for idx, item in enumerate(doc.items):
        parts = lines(item.description, 420 if delivery else 213)
        row_height = 18 + len(parts)*13
        if y-row_height < 68:
            pdf.next_page()
            y = header(page())
        if doc.layout != "minimal" and idx % 2 == 0:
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
        pdf.next_page()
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
            pdf.next_page()
            y = page()
        box(left, y-11, 143, 29, accent)
        text(left+10, y, "Pay online with iPay", 11, bold, "#ffffff")
        text(left+155, y, doc.payment_url, 8, normal, muted, limit=350)
        pdf.link(doc.payment_url, left, y-11, right-left, 29)
        y -= 37
    if doc.notes:
        notes = lines(doc.notes, 505)
        if y - 15 - len(notes)*13 < 60:
            pdf.next_page()
            y = page()
        text(left, y, "NOTES", 8, bold, accent)
        for index, part in enumerate(notes):
            text(left, y-17-13*index, part)
    return {"number": number, "filename": f"{prefix}-{number}.pdf" if doc.reference else f"{number}.pdf",
            "summary": f"{label}  {result}", "pdf_base64": base64.b64encode(pdf.finish()).decode()}
