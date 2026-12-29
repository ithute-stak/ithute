"""Ithute Docs. Render an authenticated, single-request business PDF in memory."""

import base64
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal
from uuid import UUID, uuid4

import httpx
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .pdf import BusinessPDF, logo_image

KINDS = {
    "invoice": ("Invoice", "INV", "Bill to", "Due date", "Amount due"),
    "quotation": ("Quotation", "QTN", "Prepared for", "Valid until", "Quoted total"),
    "receipt": ("Receipt", "RCT", "Received from", "Payment method", "Amount received"),
    "payslip": ("Payslip", "PAY", "Employee", "Pay period", "Net pay"),
    "delivery": (
        "Delivery note",
        "DLV",
        "Deliver to",
        "Delivery address",
        "Units delivered",
    ),
}
Money = Annotated[str, StringConstraints(pattern=r"^[0-9]{1,9}(\.[0-9]{1,2})?$")]
Label = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=100,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]


Layout = Literal[
    "classic",
    "banner",
    "minimal",
    "executive",
    "modern",
    "elegant",
    "corporate",
    "emerald",
    "luxury",
    "commercial",
    "legal",
    "creative",
]
ShortText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, max_length=90, pattern=r"^[^\x00-\x1f\x7f]*$"
    ),
]


class Line(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: Label
    quantity: int = Field(default=1, strict=True, ge=1, le=99999)
    price: Money = "0"
    deduction: bool = False


class Stationery(BaseModel):
    primary_color: str = Field(
        default="", pattern=r"^$|^#[a-fA-F0-9]{6}$", exclude_if=lambda v: not v
    )
    secondary_color: str = Field(
        default="", pattern=r"^$|^#[a-fA-F0-9]{6}$", exclude_if=lambda v: not v
    )
    letterhead: str = Field(default="", max_length=350000, exclude_if=lambda v: not v)
    tagline: ShortText = Field(default="", exclude_if=lambda v: not v)


def foreground(color):
    def linear(channel):
        c = channel / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    light = sum(
        w * linear(c)
        for w, c in zip((0.2126, 0.7152, 0.0722), bytes.fromhex(color[1:]))
    )
    return "#000000" if light > 0.179 else "#ffffff"


class PrintDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    footer: str = Field(default="", max_length=180, pattern=r"^[^\x00-\x1f\x7f]*$")
    signed_by: ShortText = ""
    signature: str = Field(default="", max_length=80000)
    bank: ShortText = ""
    holder: ShortText = ""
    account: ShortText = ""
    branch: ShortText = ""
    reference: ShortText = ""


class Document(Stationery):
    print_details: PrintDetails | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Literal["invoice", "quotation", "receipt", "payslip", "delivery"]
    company: Label
    contact: str = Field(default="", max_length=110, pattern=r"^[^\x00-\x1f\x7f]*$")
    party: Label
    customer_id: UUID | None = None
    employee_id: UUID | None = None
    allowance_indices: list[int] | None = Field(
        default=None, max_length=49, exclude_if=lambda v: v is None
    )
    payment_url: str = Field(
        default="",
        pattern=r"^$|^https://(portal\.)?pay\.ithute\.co\.ls/p/p_[A-Za-z0-9]{12,22}$",
    )
    issued: date
    detail: Label
    reference: str = Field(default="", pattern=r"^[A-Za-z0-9_-]{0,24}$")
    currency: Literal["LSL", "ZAR", "USD", "EUR", "GBP"] = "LSL"
    layout: Layout = "classic"
    registration: ShortText = ""
    vat_number: ShortText = ""
    signatory: ShortText = ""
    payment_terms: ShortText = ""
    closing: ShortText = ""
    ship_to: ShortText = ""
    purchase_order: ShortText = ""
    accent: Literal["jade", "navy", "plum"] = "jade"
    logo: str = Field(default="", max_length=350000)
    notes: str = Field(default="", max_length=400)
    tax: str = Field(default="0", pattern=r"^[0-9]{1,3}(\.[0-9]{1,2})?$")
    items: list[Line] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def validate_document(self):
        if self.allowance_indices is not None and (
            self.kind != "payslip"
            or any(
                i <= 0 or i >= len(self.items) or self.items[i].deduction
                for i in self.allowance_indices
            )
        ):
            raise ValueError("Invalid payslip allowance")
        if self.employee_id and (self.kind != "payslip" or self.customer_id):
            raise ValueError("Invalid employee link")
        if self.payment_url and self.kind != "invoice":
            raise ValueError("Payment links are for invoices only")
        if self.kind in ("quotation", "invoice"):
            deadline = date.fromisoformat(self.detail)
            if deadline < self.issued or self.detail != deadline.isoformat():
                raise ValueError("Invalid deadline")
        if Decimal(self.tax) > 100 or (
            self.kind in ("payslip", "delivery") and Decimal(self.tax)
        ):
            raise ValueError("Invalid tax")
        if self.kind != "payslip" and any(line.deduction for line in self.items):
            raise ValueError("Only payslips support deductions")
        if self.kind == "delivery" and any(Decimal(line.price) for line in self.items):
            raise ValueError("Delivery notes use quantities only")
        return self


def money(value):
    return f"{value:,.2f}"


def totals(doc, *, worker_url):
    gross = deductions = Decimal(0)
    rows = []
    for line in doc.items:
        amount = Decimal(line.price) * line.quantity
        if line.deduction:
            deductions += amount
        else:
            gross += amount
        rows.append(f"{line.quantity}:{line.price}:{int(line.deduction)}")
    tax = (gross * Decimal(doc.tax) / 100).quantize(
        Decimal(".01"), rounding=ROUND_HALF_UP
    )
    total = gross - deductions + tax
    if total < 0 or (doc.kind == "receipt" and total == 0):
        raise ValueError("Check payment or deductions")
    values = {"gross": gross, "deductions": deductions, "tax": tax, "total": total}
    if doc.kind != "delivery":
        response = httpx.post(
            worker_url + "/v1/documents/totals",
            data={"tax": doc.tax, "items": ";".join(rows)},
            timeout=5,
        )
        response.raise_for_status()
        try:
            verified = response.json()
        except ValueError:
            raise RuntimeError("Unreadable document totals") from None
        if verified != {key: f"{value:.2f}" for key, value in values.items()}:
            raise RuntimeError("Document totals did not reconcile")
    return values


def payment_receipt(invoice, sender, payment):
    """Render the ledger snapshot, without applying invoice taxes a second time."""
    amount = Decimal(payment["amount"])
    # A payment can cover multiple lines and exceed a single item's price limit.
    line = invoice.items[0].model_copy(
        update={
            "description": f"Payment for invoice {invoice.reference}",
            "quantity": 1,
            "price": payment["amount"],
            "deduction": False,
        }
    )
    receipt = invoice.model_copy(
        update={
            "kind": "receipt",
            "issued": date.fromisoformat(payment["receipt_date"]),
            "layout": payment.get("receipt_layout", invoice.layout),
            "print_details": PrintDetails(**payment["receipt_details"])
            if payment.get("receipt_details")
            else None,
            "detail": payment["receipt"],
            "reference": payment["receipt_number"],
            "tax": "0",
            "payment_url": "",
            "items": [line],
            "closing": "Thank you for your payment.",
            "notes": f"Remaining balance after this payment: {invoice.currency} {money(Decimal(payment['balance_after']))}",
        }
    )
    return _render(receipt, sender, {"total": amount}, recorded_payment=True)


def render(doc, sender, *, totals, draft=False):
    return _render(doc, sender, totals(doc), draft=draft)


def _render(doc, sender, values, *, draft=False, recorded_payment=False):
    title, prefix, party, detail, label = KINDS[doc.kind]
    if "/pay/chk_" in doc.payment_url:
        label = "Invoice total"
    number = doc.reference or f"{prefix}-{doc.issued.year}-{uuid4().hex[:10].upper()}"
    logo = logo_image(doc.logo)
    letterhead = logo_image(doc.letterhead)
    details = doc.print_details or PrintDetails()
    signature = logo_image(details.signature)
    if recorded_payment:
        detail = "Payment reference"
    delivery = doc.kind == "delivery"
    payroll = doc.kind == "payslip"
    accent = {"jade": "#086452", "navy": "#215495", "plum": "#773962"}[doc.accent]
    ink, muted, tint = "#142d39", "#49606b", "#eff4f6"
    pdf = BusinessPDF(f"{title} {number}", doc.company)
    width, height = pdf.width, pdf.height
    left, right = 40, width - 40
    normal, bold = False, True
    box, text, lines = pdf.box, pdf.text, pdf.lines

    style = doc.layout
    if style == "corporate":
        accent, tint = "#18447b", "#e9f2fc"
    elif style == "emerald":
        accent, tint = "#04644e", "#e2f7ee"
    elif style == "luxury":
        accent, ink, tint = "#79581b", "#191e31", "#faf5e9"
    elif style == "legal":
        accent, ink, tint = "#27272a", "#202125", "#f8f8f8"
    if doc.primary_color:
        accent = doc.primary_color
        tint = "#" + "".join(
            f"{round(238 + n / 15):02x}" for n in bytes.fromhex(accent[1:])
        )
    highlight = doc.secondary_color or accent
    heading_ink = (
        ink if doc.primary_color and foreground(accent) == "#000000" else accent
    )
    dark = style in ("executive", "luxury", "commercial")
    bar = ink if dark else accent
    on_bar = foreground(bar) if doc.primary_color else "#ffffff"

    footer = lines(details.footer, right - left, 8) if details.footer else []
    reserve = 10 * len(footer) + 6 if footer else 0

    def page(first=False):
        banner = style in ("banner", "executive", "luxury", "corporate")
        if style in ("modern", "emerald"):
            box(0, 0, 12, height, accent)
            box(0, height - 16, 175, 16, accent)
        if style == "creative":
            for i, color in enumerate(
                (
                    accent,
                    doc.secondary_color or "#f0bc64",
                    doc.primary_color or "#d96558",
                    ink,
                )
            ):
                box(i * width / 4, height - 21, width / 4 + 1, 21, color)
        if style == "commercial":
            box(0, height - 22, width, 22, ink)
            box(0, height - 22, 160, 22, accent)
        if style in ("legal", "elegant"):
            box(left, 814, right - left, 2, accent)
            box(left, 809, right - left, 0.6, accent)
        if style == "corporate":
            box(0, 0, width, 12, accent)
        if style == "luxury":
            box(0, 0, width, 14, ink)
            box(0, 14, width, 3, doc.secondary_color or "#dbba75")
            box(0, 723, width, 4, doc.secondary_color or "#dbba75")
        if style == "executive":
            box(0, 719, width, 8, accent)
        if draft:
            text(left, 52 + reserve, "DRAFT", 9, bold, heading_ink)
        if doc.layout == "classic":
            box(0, height - 8, width, 8, accent)
        elif banner:
            box(0, 727, width, height - 727, bar)
        else:
            box(360, 730, right - 360, 1, accent)
        start = left
        if logo:
            if banner:
                box(left - 4, 736, 70, 68, "#ffffff")
            pdf.logo(logo, left, 740, 62, 60)
            start += 74
        name = lines(doc.company, 350 - start, 13, bold)
        if banner and len(name) > 4:
            box(0, 727 - (len(name) - 4) * 15, width, (len(name) - 4) * 15 + 1, bar)
        brand = (
            "#dbba75"
            if style == "luxury" and not doc.primary_color
            else on_bar
            if banner
            else heading_ink
        )
        for index, part in enumerate(name):
            text(start, 789 - index * 15, part, 13, bold, brand)
        text(right, 779, title, 24, bold, on_bar if banner else ink, True, 190)
        text(right, 755, number, 11, bold, brand, True, 190)
        text(
            right,
            737,
            doc.issued.strftime("%d %b %Y"),
            10,
            normal,
            on_bar if banner else muted,
            True,
        )
        y = min(710 if banner else 716, 770 - len(name) * 15)
        if doc.primary_color or doc.secondary_color:
            box(left, y + 5, right - left, 2, highlight)
            box(left, y + 5, 118, 2, accent)
            y -= 9
        if letterhead:
            pdf.logo(letterhead, left, y - 59, right - left, 63)
            y -= 72
        if doc.tagline:
            text(left, y, doc.tagline, 10, bold, heading_ink, limit=right - left)
            y -= 16
        identifiers = "   /   ".join(
            f"{k} {v}"
            for k, v in (("Reg.", doc.registration), ("VAT", doc.vat_number))
            if v
        )
        for info in (doc.contact, identifiers):
            if info:
                for part in lines(info, 510, 9):
                    text(left, y, part, 9, normal, muted)
                    y -= 12
        box(left, 48 + reserve, right - left, 1, doc.secondary_color or tint)
        for i, part in enumerate(footer):
            text(left, 36 + reserve - i * 10, part, 8, normal, ink)
        text(left, 30, sender, 8, normal, muted, limit=330)
        text(right, 30, f"{number}   /   {pdf.page}", 8, normal, muted, True)
        if first:
            y -= 28

            def pair(y, entries):
                count = 0
                for x, heading, value in entries:
                    if not value:
                        continue
                    text(x, y, heading.upper(), 8, bold, heading_ink)
                    parts = lines(value, 230, 11, bold)
                    for i, part in enumerate(parts):
                        text(x, y - 18 - i * 14, part, 11, bold)
                    count = max(count, len(parts))
                return y - (32 + 14 * count)

            y = pair(y, ((left, party, doc.party), (315, detail, doc.detail)))
            if doc.kind in ("invoice", "quotation") and (
                doc.ship_to or doc.purchase_order
            ):
                y = pair(
                    y,
                    (
                        (left, "Ship to", doc.ship_to),
                        (315, "Purchase order", doc.purchase_order),
                    ),
                )
        return y

    def header(y):
        label_color = on_bar
        if style in ("minimal", "legal", "elegant", "modern"):
            if style == "legal":
                box(left, y, right - left, 1, ink)
            label_color = ink
            box(left, y - 26, right - left, 1, accent)
        else:
            box(left, y - 26, right - left, 26, bar)
        for x, heading in [
            (left + 10, "DESCRIPTION"),
            (right - 10 if delivery else 307, "QTY"),
        ]:
            text(x, y - 17, heading, 8, bold, label_color, x != left + 10)
        if not delivery:
            text(404, y - 17, "RATE", 8, bold, label_color, True)
            text(
                right - 10,
                y - 17,
                f"AMOUNT  ({doc.currency})",
                8,
                bold,
                label_color,
                True,
            )
        return y - 26

    y = header(page(True))
    for idx, item in enumerate(doc.items):
        parts = lines(item.description, 420 if delivery else 213)
        row_height = 18 + len(parts) * 13
        if y - row_height < 68 + reserve:
            pdf.next_page()
            y = header(page())
        if style not in ("minimal", "elegant", "legal") and idx % 2 == 0:
            box(left, y - row_height, right - left, row_height, tint)
        for i, part in enumerate(parts):
            text(left + 10, y - 19 - i * 13, part)
        text(right - 10 if delivery else 307, y - 19, str(item.quantity), end=True)
        if not delivery:
            text(404, y - 19, money(Decimal(item.price)), 9, end=True, limit=88)
            amount = Decimal(item.price) * item.quantity
            text(
                right - 10,
                y - 19,
                money(-amount if item.deduction else amount),
                10,
                bold,
                end=True,
                limit=130,
            )
        y -= row_height

    if y < 185 + reserve:
        pdf.next_page()
        y = page()
    y -= 24
    if not delivery and not recorded_payment:
        for caption, value in [
            ("Gross pay" if payroll else "Subtotal", values["gross"]),
            (
                "Deductions" if payroll else f"Tax ({doc.tax}%)",
                values["deductions" if payroll else "tax"],
            ),
        ]:
            text(318, y, caption, 10, normal, muted)
            text(right - 10, y, money(value), end=True)
            y -= 19
    total_color = (
        accent if style in ("emerald", "modern", "corporate", "creative") else ink
    )
    box(283, y - 20, right - 283, 34, total_color)
    text(294, y - 7, label, 10, bold, foreground(total_color))
    result = (
        str(sum(item.quantity for item in doc.items))
        if delivery
        else f"{doc.currency} {money(values['total'])}"
    )
    text(right - 10, y - 7, result, 12, bold, foreground(total_color), True, 150)
    y -= 50
    if delivery:
        text(
            left,
            y,
            "Received by  ________________________      Signature  ___________________      Date  __________",
        )
        y -= 30
    if doc.payment_url:
        if y < 108 + reserve:
            pdf.next_page()
            y = page()
        box(left, y - 11, 143, 29, accent)
        text(left + 10, y, "Pay online with iPay", 11, bold, foreground(accent))
        text(left + 155, y, doc.payment_url, 8, normal, muted, limit=350)
        if not draft:
            pdf.link(doc.payment_url, left, y - 11, right - left, 29)
        y -= 37
    banking = []
    for name, value in (
        ("Bank", details.bank),
        ("Account holder", details.holder),
        ("Account number", details.account),
        ("Branch / code", details.branch),
        ("Reference", details.reference),
    ):
        if value:
            banking.extend(lines(f"{name}: {value}", right - left - 24, 9))
    if banking:
        block = 34 + len(banking) * 13
        if y - block < 72 + reserve:
            pdf.next_page()
            y = page()
        box(left, y - block + 8, right - left, block, tint)
        box(left, y - block + 8, 3, block, accent)
        text(left + 12, y - 9, "BANKING DETAILS", 8, bold, heading_ink)
        for i, part in enumerate(banking):
            text(left + 12, y - 26 - i * 13, part, 9, normal, ink)
        y -= block + 14
    for heading, value in [
        (
            "PAYMENT TERMS",
            doc.payment_terms if doc.kind in ("invoice", "quotation") else "",
        ),
        ("NOTES", doc.notes),
        ("AUTHORISED BY", doc.signatory if not doc.print_details else ""),
        ("", doc.closing),
    ]:
        if not value:
            continue
        parts = lines(value, 505)
        if y - 17 - len(parts) * 13 < 72 + reserve:
            pdf.next_page()
            y = page()
        if heading:
            text(left, y, heading, 8, bold, heading_ink)
            y -= 17
        for part in parts:
            text(left, y, part)
            y -= 13
        y -= 15
    signer = details.signed_by
    if signer or signature:
        names = lines(signer, right - left, 10) if signer else []
        if y - 22 - (54 if signature else 0) - len(names) * 13 < 72 + reserve:
            pdf.next_page()
            y = page()
        text(left, y, "AUTHORISED BY", 8, bold, heading_ink)
        y -= 17
        if signature:
            pdf.logo(signature, left, y - 40, 145, 46)
            box(left, y - 45, 145, 1, highlight)
            y -= 60
        for part in names:
            text(left, y, part)
            y -= 13
    return {
        "number": number,
        "filename": f"{prefix}-{number}.pdf" if doc.reference else f"{number}.pdf",
        "summary": f"{label}  {result}",
        "pdf_base64": base64.b64encode(pdf.finish()).decode(),
    }
