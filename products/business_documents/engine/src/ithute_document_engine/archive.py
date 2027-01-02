"""Mailbox-owned editable sources. The list never loads logos or item details."""

import calendar
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal
from uuid import UUID, uuid4, uuid5

from fastapi import HTTPException
from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    TypeAdapter,
    model_validator,
)
from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError

from .documents import (
    KINDS,
    Document,
    Label,
    Layout,
    Line,
    Money,
    PrintDetails,
    ShortText,
    Stationery,
)
from .pdf import logo_image


def register_tables(metadata):
    archive = Table(
        "imail_archive",
        metadata,
        Column("id", Uuid, primary_key=True),
        Column(
            "mailbox_id",
            Uuid,
            ForeignKey("mailboxes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("category", String(12), nullable=False),
        Column("revision", Integer, nullable=False),
        Column("updated", DateTime(timezone=True), nullable=False),
        Column("caption", Text, nullable=False),
        Column("payload", Text, nullable=False),
        Index("ix_imail_archive_owner", "mailbox_id", "category", "updated"),
    )
    series = Table(
        "imail_series",
        metadata,
        Column(
            "mailbox_id",
            Uuid,
            ForeignKey("mailboxes.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        Column("series", String(16), primary_key=True),
        Column("number", BigInteger, nullable=False),
    )
    ledger = Table(
        "imail_receivables",
        metadata,
        Column(
            "id",
            Uuid,
            ForeignKey("imail_archive.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        Column(
            "mailbox_id",
            Uuid,
            ForeignKey("mailboxes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("reference_key", String(64), nullable=False),
        Column("revision", Integer, nullable=False),
        Column("payload", Text, nullable=False),
        UniqueConstraint(
            "mailbox_id", "reference_key", name="uq_imail_receivable_reference"
        ),
    )
    reviews = Table(
        "imail_reviews",
        metadata,
        Column(
            "document",
            Uuid,
            ForeignKey("imail_archive.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        Column("revision", Integer, nullable=False),
        Column(
            "reviewer",
            Uuid,
            ForeignKey("mailboxes.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        Column("status", String(16), nullable=False),
    )
    activity = Table(
        "imail_activity",
        metadata,
        Column("id", Uuid, primary_key=True),
        Column(
            "mailbox_id",
            Uuid,
            ForeignKey("mailboxes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("recorded", DateTime(timezone=True), nullable=False),
        Column("event", Text, nullable=False),
        Index("ix_imail_activity_owner", "mailbox_id", "recorded"),
    )
    return archive, series, ledger, activity, reviews


Category = Literal[
    "employee", "document", "profile", "customer", "supplier", "product", "service"
]


class DirectoryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    category: Literal["customer", "supplier", "product", "service"]
    name: Label
    contact: str = Field(default="", max_length=110, pattern=r"^[^\x00-\x1f\x7f]*$")
    address: str = Field(default="", max_length=180, pattern=r"^[^\x00-\x1f\x7f]*$")
    phone: str = Field(default="", max_length=40, pattern=r"^[^\x00-\x1f\x7f]*$")
    price: Money | None = None
    currency: Literal["LSL", "ZAR", "USD", "EUR", "GBP"] | None = None

    @model_validator(mode="after")
    def valid_fields(self):
        if self.category in ("product", "service"):
            if self.price is None or not self.currency or self.contact:
                raise ValueError("Provide catalogue price and currency")
        elif self.price is not None or self.currency is not None:
            raise ValueError("Contacts do not have prices")
        return self


class RecurringItem(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Literal["allowance", "deduction", "pension"]
    description: Label
    price: Money


def allowance_label(text):
    return bool(re.search(r"\ballowances?\b", text, re.I))


def tax_label(text):
    return bool(
        re.search(
            r"\b(?:p\W*a\W*y\W*e|pay\s+as\s+you\s+earn|(?:income\s+)?tax)\b", text, re.I
        )
    )


class Employee(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    category: Literal["employee"]
    number: str = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    name: Label
    email: EmailStr
    company: Label
    position: ShortText = ""
    currency: Literal["LSL", "ZAR", "USD", "EUR", "GBP"] = "LSL"
    salary: Money
    paye_mode: Literal["resident", "manual"] | None = None
    recurring: list[RecurringItem] = Field(default_factory=list, max_length=48)
    active: bool = Field(default=True, strict=True)

    @model_validator(mode="after")
    def validate_employee(self):
        self.number = self.number.upper()
        if self.paye_mode is None:
            self.paye_mode = "resident" if self.currency == "LSL" else "manual"
        if self.paye_mode == "resident" and self.currency != "LSL":
            raise ValueError("Resident PAYE requires LSL")
        labels = set()
        for item in self.recurring:
            label = " ".join(item.description.casefold().split())
            if Decimal(item.price) <= 0 or label in labels or tax_label(label):
                raise ValueError(
                    "Check recurring amounts, duplicate names and tax entries"
                )
            labels.add(label)
        if Decimal(self.salary) <= 0:
            raise ValueError("Invalid employee details")
        return self


class MonthlyPayslip(BaseModel):
    model_config = ConfigDict(extra="forbid")
    employee_id: UUID
    revision: int = Field(ge=1)
    month: str = Field(pattern=r"^[1-9][0-9]{3}-(0[1-9]|1[0-2])$")
    salary: Money
    adjustments: list[Line] = Field(default_factory=list, max_length=49)


class Profile(Stationery):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    company: Label
    contact: str = Field(default="", max_length=110, pattern=r"^[^\x00-\x1f\x7f]*$")
    logo: str = Field(default="", max_length=350000)
    layout: Layout = "classic"
    details_by_kind: dict[
        Literal["invoice", "quotation", "receipt", "delivery", "payslip"], PrintDetails
    ] = Field(default_factory=dict, exclude_if=lambda value: not value)
    layouts: dict[
        Literal["invoice", "quotation", "receipt", "delivery", "payslip"], Layout
    ] = Field(default_factory=dict, exclude_if=lambda value: not value)

    def design(self, kind):
        return self.layouts.get(kind, self.layout)

    def payroll_fields(self):
        data = self.model_dump(
            exclude={
                "company",
                "currency",
                "payment_terms",
                "closing",
                "layouts",
                "details_by_kind",
            }
        )
        if "payslip" in self.details_by_kind:
            data["print_details"] = self.details_by_kind["payslip"]
        return {**data, "layout": self.design("payslip")}

    registration: ShortText = ""
    vat_number: ShortText = ""
    signatory: ShortText = ""
    payment_terms: ShortText = ""
    closing: ShortText = ""
    accent: Literal["jade", "navy", "plum"]
    currency: Literal["LSL", "ZAR", "USD", "EUR", "GBP"]


class Save(BaseModel):
    model_config = ConfigDict(extra="forbid")
    data: Document | Profile | DirectoryEntry | Employee
    track: bool = False
    id: UUID | None = None
    revision: int = Field(default=0, ge=0, lt=2147483647)

    @model_validator(mode="after")
    def valid_request(self):
        if (self.id is None) != (self.revision == 0):
            raise ValueError("Provide both ID and revision for updates")
        if isinstance(self.data, Document) and not self.data.reference:
            raise ValueError("Preview first to assign a reference")
        if self.track and (
            not isinstance(self.data, Document) or self.data.kind != "invoice"
        ):
            raise ValueError("Only invoices can be tracked")
        return self


class BrandChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    revision: int = Field(ge=1)
    clear: bool = False


def resident_paye(month, gross, pension):
    """RSL https://www.rsl.org.ls/PAYE%20Tax%20Calculator (2026/27, monthly LSL)."""
    if not "2026-04" <= month <= "2027-03":
        raise HTTPException(422, "No verified PAYE schedule for this pay month")
    lower = Decimal("6480")
    relief = min(pension, gross * Decimal("0.20"))
    taxable = gross - relief
    liability = min(taxable, lower) * Decimal("0.20") + max(
        taxable - lower, 0
    ) * Decimal("0.30")
    tax = max(Decimal(0), liability - Decimal("1020")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return taxable, tax


def payroll_lines(employee, month, salary, adjustments):
    if Decimal(salary) <= 0 or any(Decimal(item.price) <= 0 for item in adjustments):
        raise ValueError("Use positive amounts")
    items = [Line(description="Basic salary", price=salary)]
    pension = Decimal(0)
    for item in employee.recurring:
        items.append(
            Line(
                description=item.description,
                price=item.price,
                deduction=item.kind != "allowance",
            )
        )
        if item.kind == "pension":
            pension += Decimal(item.price)
    items.extend(adjustments)
    gross = sum(Decimal(i.price) * i.quantity for i in items if not i.deduction)
    notes = "Manual tax"
    if employee.paye_mode == "resident":
        if any(tax_label(i.description) for i in adjustments):
            raise ValueError("PAYE already calculated")
        taxable, tax = resident_paye(month, gross, pension)
        items.append(
            Line(
                description="PAYE (Lesotho 2026/27)", price=f"{tax:.2f}", deduction=True
            )
        )
        notes = f"PAYE 2026/27 · Taxable LSL {taxable:.2f} · PAYE LSL {tax:.2f}"
    deductions = sum(Decimal(i.price) * i.quantity for i in items if i.deduction)
    if deductions > gross or len(items) > 50:
        raise ValueError("Check deductions and item count")
    return (
        items,
        notes,
        f"Gross {gross:.2f} · Deductions {deductions:.2f} · Net {employee.currency} {gross - deductions:.2f}",
    )


class Payment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    amount: str = Field(pattern=r"^[0-9]{1,17}(\.[0-9]{1,2})?$")
    receipt: Label
    kind: Literal["payment", "credit"] = "payment"
    reason: Label | None = None


def balance(data):
    return Decimal(data["total"]) - sum(Decimal(p["amount"]) for p in data["payments"])


LOCAL = timezone(timedelta(hours=2))


def local_today():
    return datetime.now(LOCAL).date()


class Reversal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    original: Label
    reason: Label


class Repeat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    action: Literal["start", "stop", "generate"]


def following_month(day, anchor):
    year, month = day.year + day.month // 12, day.month % 12 + 1
    return date(year, month, min(anchor, calendar.monthrange(year, month)[1]))


class Assignment(BaseModel):
    reviewer: str = Field(min_length=3, max_length=320)
    revision: int = Field(ge=1)


class Decision(BaseModel):
    status: Literal["approved", "rejected"]
    revision: int = Field(ge=1)


class PayrollMonth(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: str = Field(pattern=r"^[1-9][0-9]{3}-(0[1-9]|1[0-2])$")


class PayrollReview(PayrollMonth):
    employee_id: UUID
    revision: int = Field(ge=1)


class PayrollDelivery(PayrollReview):
    ticket: str = Field(min_length=1, max_length=4096)


@dataclass(frozen=True)
class Archive:
    archive: Table
    series: Table
    ledger: Table
    activity: Table
    reviews: Table
    Mailbox: Any
    MailboxStatus: Any
    encrypt_secret: Callable
    decrypt_secret: Callable
    hash_token: Callable
    render: Callable
    totals: Callable
    today: Callable

    def owner(self, db, address):
        mailbox = db.scalar(
            select(self.Mailbox.id).where(
                self.Mailbox.address == address.lower(),
                self.Mailbox.status == self.MailboxStatus.active,
            )
        )
        if mailbox is None:
            raise HTTPException(403, "An active mailbox is required")
        return mailbox

    def preferences(self, db, mailbox, *, lock=False):
        c = self.archive.c
        query = select(c.payload).where(
            c.id == uuid5(mailbox, "document-branding"),
            c.mailbox_id == mailbox,
            c.category == "branding",
        )
        raw = db.scalar(query.with_for_update() if lock else query)
        return (
            json.loads(self.decrypt_secret(raw))
            if raw
            else {"active": None, "defaults": {}}
        )

    def default_profile(self, db, mailbox, company=None):
        prefs = self.preferences(db, mailbox)
        key = company.strip().casefold() if company is not None else prefs["active"]
        selected = prefs["defaults"].get(key)
        if selected:
            entry = self.read(db, mailbox, UUID(selected))
            if (
                isinstance(entry["data"], Profile)
                and entry["data"].company.casefold() == key
            ):
                return entry
        return None

    def branded_copy(self, db, mailbox, source):
        selected = self.default_profile(db, mailbox, source.company)
        if not selected:
            return source
        fields = (
            "logo",
            "accent",
            "layout",
            "letterhead",
            "primary_color",
            "secondary_color",
            "tagline",
        )
        profile = selected["data"]
        changes = {name: getattr(profile, name) for name in fields}
        changes["layout"] = profile.design(source.kind)
        changes["print_details"] = profile.details_by_kind.get(source.kind)
        changes["signatory"] = profile.signatory
        return source.model_copy(update=changes)

    def choose_brand(self, db, mailbox, choice):
        c = self.archive.c
        row = db.execute(
            select(c.revision, c.caption)
            .where(c.mailbox_id == mailbox, c.category == "profile", c.id == choice.id)
            .with_for_update()
        ).one_or_none()
        if not row:
            raise HTTPException(404, "Profile unavailable")
        if row.revision != choice.revision:
            raise HTTPException(409, "Refresh the saved profile")
        key = self.decrypt_secret(row.caption).strip().casefold()
        entry = uuid5(mailbox, "document-branding")
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
        db.execute(
            insert(self.archive)
            .values(
                id=entry,
                mailbox_id=mailbox,
                category="branding",
                revision=0,
                updated=datetime.now(timezone.utc),
                caption=self.encrypt_secret("Preferences"),
                payload=self.encrypt_secret(
                    json.dumps({"active": None, "defaults": {}})
                ),
            )
            .on_conflict_do_nothing(index_elements=[c.id])
        )
        prefs = self.preferences(db, mailbox, lock=True)
        if choice.clear:
            if prefs["defaults"].get(key) != str(choice.id):
                raise HTTPException(409, "Default changed")
            del prefs["defaults"][key]
            if prefs["active"] == key:
                prefs["active"] = None
        else:
            prefs["defaults"][key] = str(choice.id)
            prefs["active"] = key
        values = dict(
            updated=datetime.now(timezone.utc),
            payload=self.encrypt_secret(json.dumps(prefs)),
        )
        result = db.execute(
            update(self.archive)
            .where(c.id == entry, c.mailbox_id == mailbox, c.category == "branding")
            .values(revision=c.revision + 1, **values)
        )
        if result.rowcount != 1:
            raise HTTPException(409, "Refresh business profiles")
        db.commit()
        return {"active": prefs["active"] == key, "is_default": not choice.clear}

    def listing(self, db, mailbox, category, offset, search="", kind=""):
        c = self.archive.c
        query = (
            select(c.id, c.revision, c.updated, c.caption)
            .where(c.mailbox_id == mailbox, c.category == category)
            .order_by(c.updated.desc(), c.id.desc())
            .offset(offset)
            .limit(26)
        )
        if search or kind:
            # Filter decrypted captions only. Never persist plaintext customer search terms.
            matches = []
            skipped = 0
            for row in db.execute(
                query.offset(None).limit(None).execution_options(yield_per=100)
            ):
                caption = self.decrypt_secret(row.caption)
                if kind and not caption.startswith(KINDS[kind][0] + " "):
                    continue
                if search.casefold() not in caption.casefold():
                    continue
                if skipped < offset:
                    skipped += 1
                    continue
                matches.append(row)
                if len(matches) == 26:
                    break
            rows = matches
        else:
            rows = db.execute(query).all()
        items = [
            {
                "id": row.id,
                "revision": row.revision,
                "updated": row.updated,
                "caption": self.decrypt_secret(row.caption),
            }
            for row in rows[:25]
        ]
        if category == "profile":
            prefs = self.preferences(db, mailbox)
            for item in items:
                key = item["caption"].strip().casefold()
                chosen = prefs["defaults"].get(key) == str(item["id"])
                item.update(is_default=chosen, active=chosen and prefs["active"] == key)
        if category == "document":
            ids = [item["id"] for item in items]
            statuses = {
                row.id: self.invoice_status(
                    json.loads(self.decrypt_secret(row.payload))
                )
                for row in db.execute(
                    select(self.ledger.c.id, self.ledger.c.payload).where(
                        self.ledger.c.mailbox_id == mailbox, self.ledger.c.id.in_(ids)
                    )
                )
            }
            for item in items:
                if item["caption"].startswith(KINDS["invoice"][0] + " "):
                    item["status"] = statuses.get(item["id"], "Draft")
        return {"more": len(rows) > 25, "items": items}

    def read(self, db, mailbox, entry_id):
        c = self.archive.c
        row = db.execute(
            select(c.revision, c.category, c.payload).where(
                c.id == entry_id, c.mailbox_id == mailbox
            )
        ).one_or_none()
        if row is None or row.category == "branding":
            raise HTTPException(404, "Saved item unavailable")
        model = {"document": Document, "profile": Profile, "employee": Employee}.get(
            row.category, DirectoryEntry
        )
        tracked = (
            db.scalar(
                select(self.ledger.c.id).where(
                    self.ledger.c.id == entry_id, self.ledger.c.mailbox_id == mailbox
                )
            )
            if row.category == "document"
            else None
        )
        return {
            "id": entry_id,
            "revision": row.revision,
            "tracked": tracked is not None,
            "data": model.model_validate_json(self.decrypt_secret(row.payload)),
        }

    def autosave_invoice(self, db, mailbox, doc, entry_id, revision, draft_key):
        # The client keeps this key across retries until the first response arrives.
        create_id = uuid5(mailbox, "invoice:" + draft_key) if draft_key else None
        if entry_id or create_id:
            key = entry_id or create_id
            found = db.scalar(
                select(self.archive.c.id)
                .where(
                    self.archive.c.id == key,
                    self.archive.c.mailbox_id == mailbox,
                    self.archive.c.category == "document",
                )
                .with_for_update()
            )
            if found:
                current = self.read(db, mailbox, key)
                if current["data"].kind != "invoice":
                    raise HTTPException(409, "Expected an invoice")
                if not doc.reference and create_id:
                    doc.reference = current["data"].reference
                if current["data"] == doc:
                    return dict(
                        id=key, revision=current["revision"], tracked=current["tracked"]
                    )
                if (
                    not entry_id
                    or current["tracked"]
                    or current["revision"] != revision
                ):
                    raise HTTPException(
                        409, "Reopen the saved invoice or use it as a template"
                    )
            elif entry_id:
                raise HTTPException(404, "Invoice unavailable")
        if not doc.reference:
            doc.reference = self.next_reference(db, mailbox, doc)
        result = self.save(
            db,
            mailbox,
            Save(data=doc, id=entry_id, revision=revision),
            commit=False,
            create_id=create_id,
        )
        return dict(result, tracked=False)

    def save(self, db, mailbox, request, *, commit=True, create_id=None):
        data = request.data
        if isinstance(data, (Document, Profile)):
            logo_image(data.logo)
            logo_image(data.letterhead)
            if isinstance(data, Profile):
                for details in data.details_by_kind.values():
                    logo_image(details.signature)
            elif data.print_details:
                logo_image(data.print_details.signature)
        if isinstance(data, Document):
            if data.employee_id and not create_id:
                raise HTTPException(409, "Generate linked payslips from Employees")
            if data.customer_id:
                customer = db.scalar(
                    select(self.archive.c.payload).where(
                        self.archive.c.mailbox_id == mailbox,
                        self.archive.c.category == "customer",
                        self.archive.c.id == data.customer_id,
                    )
                )
                if (
                    not customer
                    or DirectoryEntry.model_validate_json(
                        self.decrypt_secret(customer)
                    ).name
                    != data.party
                ):
                    raise HTTPException(422, "Reselect the customer")
            amount = self.totals(data)["total"]
            category = "document"
            caption = f"{KINDS[data.kind][0]} {data.reference} · {data.party}"
            if data.kind == "payslip":
                caption += f" · {data.detail}"
        elif isinstance(data, Employee):
            category = "employee"
            create_id = uuid5(mailbox, "employee:" + data.number)
            if request.id and request.id != create_id:
                raise HTTPException(409, "Employee number cannot change")
            caption = f"{data.number} · {data.name}" + (
                "" if data.active else " · Inactive"
            )
        elif isinstance(data, DirectoryEntry):
            category = data.category
            caption = data.name + (
                f" · {data.currency} {data.price}"
                if data.price
                else f" · {data.contact}"
                if data.contact
                else ""
            )
        else:
            category = "profile"
            caption = data.company
        values = dict(
            revision=request.revision + 1,
            updated=datetime.now(timezone.utc),
            caption=self.encrypt_secret(caption),
            payload=self.encrypt_secret(data.model_dump_json()),
        )
        entry_id = request.id or create_id or uuid4()
        if request.id is None:
            try:
                db.execute(
                    self.archive.insert().values(
                        id=entry_id, mailbox_id=mailbox, category=category, **values
                    )
                )
            except IntegrityError as exc:
                db.rollback()
                if category == "employee":
                    raise HTTPException(409, "Employee number already exists") from exc
                raise
        else:
            c = self.archive.c
            # Lock in the same order for edits and track requests.
            prior = db.execute(
                select(c.category, c.payload)
                .where(c.id == entry_id, c.mailbox_id == mailbox)
                .with_for_update()
            ).one_or_none()
            if prior and prior.category == "profile" and category == "profile":
                old_profile = Profile.model_validate_json(
                    self.decrypt_secret(prior.payload)
                )
                old_key = old_profile.company.casefold()
                preserved = {
                    key: getattr(old_profile, key)
                    for key in ("layouts", "details_by_kind")
                    if key not in data.model_fields_set and getattr(old_profile, key)
                }
                if preserved:
                    values["payload"] = self.encrypt_secret(
                        data.model_copy(update=preserved).model_dump_json()
                    )
                if old_key != caption.casefold() and self.preferences(db, mailbox)[
                    "defaults"
                ].get(old_key) == str(entry_id):
                    raise HTTPException(
                        409, "Clear the default before renaming this business"
                    )
            if prior and prior.category == "employee" and isinstance(data, Employee):
                old = Employee.model_validate_json(self.decrypt_secret(prior.payload))
                if (
                    old.recurring
                    and "recurring" not in data.model_fields_set
                    or old.paye_mode != data.paye_mode
                    and "paye_mode" not in data.model_fields_set
                ):
                    raise HTTPException(409, "Refresh before changing payroll settings")
            if (
                prior
                and prior.category == "document"
                and json.loads(self.decrypt_secret(prior.payload)).get("employee_id")
            ):
                raise HTTPException(409, "Monthly payslips are locked")
            if db.scalar(
                select(self.ledger.c.id).where(
                    self.ledger.c.id == entry_id, self.ledger.c.mailbox_id == mailbox
                )
            ):
                raise HTTPException(409, "Tracked invoices are locked")
            review = db.execute(
                select(self.reviews).where(self.reviews.c.document == entry_id)
            ).one_or_none()
            if review and request.track:
                if (
                    review.status != "approved"
                    or review.revision != request.revision
                    or self.read(db, mailbox, entry_id)["data"] != data
                ):
                    raise HTTPException(409, "This version requires approval")
            if review and not request.track and category == "document":
                db.execute(
                    self.reviews.update()
                    .where(self.reviews.c.document == entry_id)
                    .values(status="changed")
                )
            result = db.execute(
                update(self.archive)
                .where(
                    c.id == entry_id,
                    c.mailbox_id == mailbox,
                    c.category == category,
                    c.revision == request.revision,
                )
                .values(**values)
            )
            if result.rowcount != 1:
                raise HTTPException(409, "Saved item changed or unavailable")
        if request.track:
            if amount <= 0:
                raise HTTPException(422, "A tracked invoice requires a positive total")
            snapshot = dict(
                reminders_enabled=True,
                tracked_at=datetime.now(LOCAL).isoformat(),
                customer_id=str(data.customer_id) if data.customer_id else None,
                issued=data.issued.isoformat(),
                reference=data.reference,
                party=data.party,
                due=data.detail,
                currency=data.currency,
                total=f"{amount:.2f}",
                payments=[],
            )
            try:
                db.execute(
                    self.ledger.insert().values(
                        id=entry_id,
                        mailbox_id=mailbox,
                        revision=1,
                        reference_key=self.hash_token(
                            f"{mailbox}:{data.reference.upper()}"
                        ),
                        payload=self.encrypt_secret(json.dumps(snapshot)),
                    )
                )
            except IntegrityError as exc:
                db.rollback()
                raise HTTPException(409, "Invoice reference already tracked") from exc
        self.log_event(
            db,
            mailbox,
            "Tracked invoice"
            if request.track
            else ("Updated " if request.id else "Saved ") + category,
            entry_id,
            values["revision"],
        )
        if commit:
            db.commit()
        return {"id": entry_id, "revision": values["revision"]}

    def employer_brand(self, db, mailbox, company):
        selected = self.default_profile(db, mailbox, company)
        if selected:
            return selected["data"].payroll_fields()
        # Never guess across multiple profiles with the same employer name.
        c = self.archive.c
        matches = []
        for row in db.execute(
            select(c.id, c.caption).where(
                c.mailbox_id == mailbox, c.category == "profile"
            )
        ):
            if (
                self.decrypt_secret(row.caption).strip().casefold()
                == company.strip().casefold()
            ):
                matches.append(row.id)
                if len(matches) > 1:
                    return {}
        if not matches:
            return {}
        profile = self.read(db, mailbox, matches[0])["data"]
        if profile.company.casefold() != company.strip().casefold():
            return {}
        return profile.payroll_fields()

    def monthly_payslip(self, db, mailbox, request, *, preview=False):
        c = self.archive.c
        row = db.execute(
            select(c.payload, c.revision)
            .where(
                c.mailbox_id == mailbox,
                c.id == request.employee_id,
                c.category == "employee",
            )
            .with_for_update()
        ).one_or_none()
        if not row:
            raise HTTPException(404, "Employee unavailable")
        employee = Employee.model_validate_json(self.decrypt_secret(row.payload))
        if row.revision != request.revision or not employee.active:
            raise HTTPException(409, "Refresh employee profile")
        key = uuid5(request.employee_id, "payslip:" + request.month)
        if db.scalar(select(c.id).where(c.mailbox_id == mailbox, c.id == key)):
            raise HTTPException(409, "Payslip already exists for this month")
        items, tax_note, summary = payroll_lines(
            employee, request.month, request.salary, request.adjustments
        )
        if preview:
            return {"summary": summary, "tax_note": tax_note}
        notes = f"Employee number {employee.number}"
        if employee.position:
            notes += f" · {employee.position}"
        allowances = [
            i
            for i, item in enumerate(employee.recurring, 1)
            if item.kind == "allowance"
        ]
        allowances.extend(
            i
            for i, line in enumerate(request.adjustments, 1 + len(employee.recurring))
            if not line.deduction and allowance_label(line.description)
        )
        doc = Document(
            **self.employer_brand(db, mailbox, employee.company),
            kind="payslip",
            employee_id=request.employee_id,
            allowance_indices=allowances,
            party=employee.name,
            company=employee.company,
            issued=self.today(),
            currency=employee.currency,
            detail=request.month,
            notes=notes + " · " + tax_note,
            items=items,
        )
        doc.reference = self.next_reference(db, mailbox, doc)
        return self.save(db, mailbox, Save(data=doc), create_id=key)

    def next_reference(self, db, mailbox, doc):
        key = f"{KINDS[doc.kind][1]}-{doc.issued.year}"
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
        stmt = insert(self.series).values(mailbox_id=mailbox, series=key, number=1)
        number = db.scalar(
            stmt.on_conflict_do_update(
                index_elements=[self.series.c.mailbox_id, self.series.c.series],
                set_={"number": self.series.c.number + 1},
            ).returning(self.series.c.number)
        )
        return f"{key}-{number:06d}"

    def locked(self, db, mailbox, entry_id, revision):
        c = self.ledger.c
        row = db.execute(
            select(c.payload, c.revision)
            .where(c.id == entry_id, c.mailbox_id == mailbox)
            .with_for_update()
        ).one_or_none()
        if row is None:
            raise HTTPException(404, "Invoice unavailable")
        data = json.loads(self.decrypt_secret(row.payload))
        if row.revision != revision:
            raise HTTPException(409, "Refresh the invoice")
        return data

    def persist(self, db, mailbox, entry_id, revision, data, action):
        c = self.ledger.c
        result = db.execute(
            update(self.ledger)
            .where(c.id == entry_id, c.mailbox_id == mailbox, c.revision == revision)
            .values(
                revision=revision + 1, payload=self.encrypt_secret(json.dumps(data))
            )
        )
        if result.rowcount != 1:
            raise HTTPException(409, "Refresh the invoice")
        self.log_event(db, mailbox, action, entry_id, revision + 1)
        db.commit()
        return {"balance": f"{balance(data):.2f}"}

    def record(self, db, mailbox, entry_id, payment):
        data = self.locked(db, mailbox, entry_id, payment.revision)
        if data.get("ipay", {}).get("status") not in (None, "failed", "expired"):
            raise HTTPException(
                409, "Reconcile the hosted checkout before adjusting this balance"
            )
        entries = data["payments"]
        timestamp = datetime.now(timezone.utc).isoformat()
        if isinstance(payment, Reversal):
            original = next(
                (
                    p
                    for p in entries
                    if p["receipt"] == payment.original
                    and p.get("kind", "payment") == "payment"
                ),
                None,
            )
            if not original or any(
                p.get("reverses") == payment.original for p in entries
            ):
                raise HTTPException(409, "Payment missing or already reversed")
            entries.append(
                dict(
                    kind="reversal",
                    receipt="REV-" + uuid4().hex,
                    amount=f"{-Decimal(original['amount']):.2f}",
                    recorded=timestamp,
                    reverses=payment.original,
                    reason=payment.reason,
                )
            )
        else:
            if payment.receipt.lower().startswith("ipay-"):
                raise HTTPException(422, "Reserved payment reference")
            if any(
                p["receipt"].casefold() == payment.receipt.casefold() for p in entries
            ):
                raise HTTPException(409, "Duplicate reference")
            amount = Decimal(payment.amount)
            if not 0 < amount <= balance(data):
                raise HTTPException(422, "Amount outside outstanding balance")
            if payment.kind == "credit" and not payment.reason:
                raise HTTPException(422, "Credit note requires a reason")
            entries.append(
                dict(
                    kind=payment.kind,
                    receipt=payment.receipt,
                    amount=f"{amount:.2f}",
                    reason=payment.reason,
                    recorded=timestamp,
                )
            )
            if payment.kind == "payment":
                source = self.read(db, mailbox, entry_id)["data"]
                day = datetime.fromisoformat(timestamp).astimezone(LOCAL).date()
                receipt = source.model_copy(update={"kind": "receipt", "issued": day})
                profile = self.default_profile(db, mailbox, source.company)
                if profile and "receipt" in profile["data"].details_by_kind:
                    entries[-1]["receipt_details"] = (
                        profile["data"].details_by_kind["receipt"].model_dump()
                    )
                if profile and "receipt" in profile["data"].layouts:
                    entries[-1]["receipt_layout"] = profile["data"].design("receipt")
                entries[-1].update(
                    receipt_number=self.next_reference(db, mailbox, receipt),
                    receipt_date=day.isoformat(),
                    balance_after=f"{balance(data):.2f}",
                    receipt_status="ready",
                    receipt_attempt=0,
                )
        result = self.persist(
            db,
            mailbox,
            entry_id,
            payment.revision,
            data,
            "Recorded " + entries[-1]["kind"],
        )
        if "receipt_number" in entries[-1]:
            result.update(
                receipt_number=entries[-1]["receipt_number"],
                receipt_index=len(entries) - 1,
            )
        return result

    def repeat(self, db, mailbox, entry_id, request):
        data = self.locked(db, mailbox, entry_id, request.revision)
        source = self.read(db, mailbox, entry_id)["data"]
        today = self.today()
        due = data.get("next_issue")
        result = {}
        if request.action == "stop":
            data.pop("next_issue", None)
        elif request.action == "start":
            if due:
                raise HTTPException(409, "Already scheduled")
            first = following_month(source.issued, source.issued.day)
            if first < today:
                first = today.replace(
                    day=min(
                        source.issued.day,
                        calendar.monthrange(today.year, today.month)[1],
                    )
                )
                if first < today:
                    first = following_month(first, source.issued.day)
            if data.get("last_draft") and first <= date.fromisoformat(
                data["last_draft"]
            ):
                first = following_month(
                    date.fromisoformat(data["last_draft"]), source.issued.day
                )
            data["next_issue"] = first.isoformat()
        else:
            if not due or date.fromisoformat(due) > today:
                raise HTTPException(409, "No draft due")
            issued = date.fromisoformat(due)
            deadline = issued + (date.fromisoformat(source.detail) - source.issued)
            draft = source.model_copy(
                update={"issued": issued, "detail": deadline.isoformat()}
            )
            draft = self.branded_copy(db, mailbox, draft)
            draft.payment_url = ""
            draft.reference = self.next_reference(db, mailbox, draft)
            result = {"reference": draft.reference}
            # A reviewable source only. Do not add a receivable or send an email.
            db.execute(
                self.archive.insert().values(
                    id=uuid4(),
                    mailbox_id=mailbox,
                    category="document",
                    revision=1,
                    updated=datetime.now(timezone.utc),
                    caption=self.encrypt_secret(
                        f"Invoice draft {draft.reference} · {draft.party}"
                    ),
                    payload=self.encrypt_secret(draft.model_dump_json()),
                )
            )
            data["last_draft"] = issued.isoformat()
            data["next_issue"] = following_month(issued, source.issued.day).isoformat()
        self.persist(
            db,
            mailbox,
            entry_id,
            request.revision,
            data,
            "Monthly invoice · " + request.action,
        )
        return {**result, "next_issue": data.get("next_issue")}

    def invoice_status(self, data, today=None):
        remaining = balance(data)
        if remaining <= 0:
            return (
                "Settled"
                if any(p.get("kind") == "credit" for p in data["payments"])
                else "Paid"
            )
        if date.fromisoformat(data["due"]) < (today or self.today()):
            return "Overdue"
        if remaining < Decimal(data["total"]):
            return "Partially paid"
        return "Sent" if data.get("emailed") else "Open"

    def dashboard(self, db, mailbox):
        from .reminders import activation_date, enabled

        start = activation_date()
        today = self.today()
        invoices, outstanding = [], {}
        c = self.ledger.c
        for row in db.execute(
            select(c.id, c.revision, c.payload).where(c.mailbox_id == mailbox)
        ):
            data = json.loads(self.decrypt_secret(row.payload))
            if "ipay" in data:
                attempt = data["ipay"]
                data["ipay"] = {
                    key: attempt[key]
                    for key in (
                        "status",
                        "amount",
                        "reference",
                        "intent",
                        "recorded",
                        "expires",
                    )
                    if key in attempt
                }
                if attempt["status"] == "open" and datetime.fromisoformat(
                    attempt["expires"]
                ) > datetime.now(timezone.utc):
                    data["ipay"]["url"] = attempt["candidate"]
            for payment in data["payments"]:
                payment.pop("receipt_details", None)
            data["reminders_enabled"] = enabled(data, start)
            data["reminders_active"] = bool(start and today >= start)
            remaining = balance(data)
            currency = data["currency"]
            outstanding[currency] = outstanding.get(currency, Decimal(0)) + remaining
            status = self.invoice_status(data, today)
            data["draft_due"] = bool(
                data.get("next_issue") and data["next_issue"] <= today.isoformat()
            )
            invoices.append(
                dict(
                    data,
                    id=row.id,
                    revision=row.revision,
                    balance=f"{remaining:.2f}",
                    status=status,
                )
            )
        invoices.sort(
            key=lambda item: (item["status"] == "Paid", item["due"], item["reference"])
        )
        return {
            "items": invoices,
            "outstanding": {k: f"{v:.2f}" for k, v in outstanding.items()},
        }

    def log_event(self, db, mailbox, action, entry_id, revision, actor=None):
        event = {
            "action": action,
            "document": str(entry_id),
            "revision": revision,
            "actor": str(actor or mailbox),
        }
        db.execute(
            self.activity.insert().values(
                id=uuid4(),
                mailbox_id=mailbox,
                recorded=datetime.now(timezone.utc),
                event=self.encrypt_secret(json.dumps(event)),
            )
        )

    def history(self, db, mailbox, offset):
        c = self.activity.c
        rows = db.execute(
            select(c.recorded, c.event)
            .where(c.mailbox_id == mailbox)
            .order_by(c.recorded.desc(), c.id.desc())
            .offset(offset)
            .limit(51)
        ).all()
        return dict(
            more=len(rows) > 50,
            items=[
                dict(json.loads(self.decrypt_secret(r.event)), recorded=r.recorded)
                for r in rows[:50]
            ],
        )

    def reviewer_id(self, db, mailbox, address):
        tenant = db.scalar(
            select(self.Mailbox.tenant_id).where(self.Mailbox.id == mailbox)
        )
        return db.scalar(
            select(self.Mailbox.id).where(
                self.Mailbox.tenant_id == tenant,
                self.Mailbox.address == address.strip().lower(),
                self.Mailbox.status == self.MailboxStatus.active,
            )
        )

    def assign(self, db, mailbox, entry_id, assignment):
        actor = self.reviewer_id(db, mailbox, assignment.reviewer)
        if not actor or actor == mailbox:
            raise HTTPException(
                422, "Choose another active staff mailbox in your organisation"
            )
        c = self.archive.c
        row = db.execute(
            select(c.revision)
            .where(c.mailbox_id == mailbox, c.id == entry_id, c.category == "document")
            .with_for_update()
        ).one_or_none()
        if not row:
            raise HTTPException(404, "Document unavailable")
        if row.revision != assignment.revision or db.scalar(
            select(self.ledger.c.id).where(self.ledger.c.id == entry_id)
        ):
            raise HTTPException(409, "Document changed or already tracked")
        db.execute(self.reviews.delete().where(self.reviews.c.document == entry_id))
        db.execute(
            self.reviews.insert().values(
                document=entry_id,
                revision=row.revision,
                reviewer=actor,
                status="pending",
            )
        )
        self.log_event(
            db,
            mailbox,
            "Requested review by " + assignment.reviewer.strip(),
            entry_id,
            row.revision,
        )
        db.commit()
        return {"status": "pending"}

    def colleagues(self, mailbox):
        tenant = (
            select(self.Mailbox.tenant_id)
            .where(self.Mailbox.id == mailbox)
            .scalar_subquery()
        )
        return select(self.Mailbox.id).where(
            self.Mailbox.tenant_id == tenant,
            self.Mailbox.status == self.MailboxStatus.active,
        )

    def review_queue(self, db, mailbox):
        c, r = self.archive.c, self.reviews.c
        query = (
            select(c.id, c.caption, c.mailbox_id, c.revision, r.status, r.reviewer)
            .join_from(self.archive, self.reviews, r.document == c.id)
            .where(
                (c.mailbox_id == mailbox)
                | (
                    (r.reviewer == mailbox)
                    & c.mailbox_id.in_(self.colleagues(mailbox))
                    & (c.revision == r.revision)
                    & (r.status == "pending")
                )
            )
            .order_by(c.updated.desc())
        )
        return {
            "items": [
                dict(
                    id=row.id,
                    caption=self.decrypt_secret(row.caption),
                    revision=row.revision,
                    status=row.status,
                    assigned=row.reviewer == mailbox,
                )
                for row in db.execute(query)
            ]
        }

    def assigned_source(self, db, mailbox, entry_id, revision):
        c, r = self.archive.c, self.reviews.c
        row = db.execute(
            select(c.mailbox_id, c.payload)
            .join_from(self.archive, self.reviews, r.document == c.id)
            .where(
                c.id == entry_id,
                r.reviewer == mailbox,
                c.revision == revision,
                c.mailbox_id.in_(self.colleagues(mailbox)),
                r.revision == revision,
                r.status == "pending",
            )
        ).one_or_none()
        if not row:
            raise HTTPException(404, "Review unavailable")
        return row

    def decide(self, db, mailbox, entry_id, decision):
        db.execute(
            select(self.archive.c.id)
            .where(self.archive.c.id == entry_id)
            .with_for_update()
        )
        source = self.assigned_source(db, mailbox, entry_id, decision.revision)
        db.execute(
            self.reviews.update()
            .where(self.reviews.c.document == entry_id)
            .values(status=decision.status)
        )
        self.log_event(
            db,
            source.mailbox_id,
            "Review " + decision.status,
            entry_id,
            decision.revision,
            mailbox,
        )
        self.log_event(
            db, mailbox, "Review " + decision.status, entry_id, decision.revision
        )
        db.commit()
        return {"status": decision.status}

    def review_preview(self, db, mailbox, entry_id, revision):
        source = self.assigned_source(db, mailbox, entry_id, revision)
        address = db.scalar(
            select(self.Mailbox.address).where(self.Mailbox.id == source.mailbox_id)
        )
        return self.render(
            Document.model_validate_json(self.decrypt_secret(source.payload)), address
        )

    def invoice_ticket(self, address, doc, pdf_base64, saved=None):
        """Bind the validated source to the exact rendered PDF and sending mailbox."""
        return self.encrypt_secret(
            json.dumps(
                {
                    "draft": {"id": str(saved["id"]), "revision": saved["revision"]}
                    if saved
                    else {},
                    "purpose": "imail.invoice.v1",
                    "sender": address.lower(),
                    "pdf": self.hash_token(pdf_base64),
                    "source": doc.model_dump(mode="json"),
                },
                ensure_ascii=False,
            )
        )

    def stage_invoices(self, db, mailbox, address, attachments):
        """Stage receivables in the caller's transaction before contacting SMTP."""
        staged = []
        for item in attachments:
            token = item.get("invoice_ticket")
            if not token:
                continue
            proof = json.loads(self.decrypt_secret(token))
            if (
                proof.get("purpose") != "imail.invoice.v1"
                or proof.get("sender") != address.lower()
                or proof.get("pdf") != self.hash_token(item["content_b64"])
            ):
                raise ValueError("Invoice attachment or sender changed")
            doc = Document.model_validate(proof["source"])
            draft = proof.get("draft", {})
            request = Save(
                data=doc,
                track=True,
                id=item.get("invoice_id") or draft.get("id"),
                revision=item.get("invoice_revision") or draft.get("revision", 0),
            )
            existing = db.scalar(
                select(self.ledger.c.id).where(
                    self.ledger.c.mailbox_id == mailbox,
                    self.ledger.c.reference_key
                    == self.hash_token(f"{mailbox}:{doc.reference.upper()}"),
                )
            )
            if existing:
                saved = self.read(db, mailbox, existing)
                if (request.id and request.id != existing) or saved["data"] != doc:
                    raise HTTPException(
                        409, "Invoice reference already used by a different document"
                    )
                entry = {"id": existing, "revision": saved["revision"]}
            else:
                entry = self.save(db, mailbox, request, commit=False)
            # This change commits only after confirmed submission, including scheduled sends.
            c = self.ledger.c
            target = (c.id == entry["id"]) & (c.mailbox_id == mailbox)
            data = json.loads(
                self.decrypt_secret(
                    db.scalar(select(c.payload).where(target).with_for_update())
                )
            )
            if not data.get("emailed"):
                data["emailed"] = True
                db.execute(
                    update(self.ledger)
                    .where(target)
                    .values(payload=self.encrypt_secret(json.dumps(data)))
                )
            self.log_event(
                db, mailbox, "Emailed invoice", entry["id"], entry["revision"]
            )
            staged.append(entry)
        return staged

    def receipt_entry(self, db, mailbox, entry_id, index, *, lock=False):
        c = self.ledger.c
        query = select(self.ledger).where(c.id == entry_id, c.mailbox_id == mailbox)
        row = db.execute(query.with_for_update() if lock else query).one_or_none()
        if not row or index < 0:
            raise HTTPException(404, "Receipt unavailable")
        data = json.loads(self.decrypt_secret(row.payload))
        entries = data["payments"]
        if index >= len(entries) or not entries[index].get("receipt_number"):
            raise HTTPException(404, "Receipt unavailable")
        return row, data, entries[index]

    def receipt_customer(self, db, mailbox, source):
        if not source.customer_id:
            return None
        payload = db.scalar(
            select(self.archive.c.payload).where(
                self.archive.c.mailbox_id == mailbox,
                self.archive.c.category == "customer",
                self.archive.c.id == source.customer_id,
            )
        )
        if not payload:
            return None
        customer = DirectoryEntry.model_validate_json(self.decrypt_secret(payload))
        return customer.contact.strip() if customer.name == source.party else None

    def receipt_status(self, db, row, data, payment, status):
        # Delivery metadata must not advance the financial revision or overwrite another payment.
        payment["receipt_status"] = status
        c = self.ledger.c
        result = db.execute(
            update(self.ledger)
            .where(
                c.id == row.id,
                c.mailbox_id == row.mailbox_id,
                c.revision == row.revision,
                c.payload == row.payload,
            )
            .values(payload=self.encrypt_secret(json.dumps(data)))
        )
        if result.rowcount != 1:
            raise HTTPException(409, "Refresh the receipt")
        self.log_event(
            db,
            row.mailbox_id,
            f"Receipt {payment['receipt_number']} · {status}",
            row.id,
            row.revision,
        )
        db.commit()

    def customer_email(self, db, mailbox, source):
        contact = self.receipt_customer(db, mailbox, source)
        if not contact or re.search(r"[\s,;<>]", contact):
            return None
        try:
            return str(TypeAdapter(EmailStr).validate_python(contact))
        except ValueError:
            return None

    def payroll_staff(self, db, mailbox):
        c = self.archive.c
        rows = db.execute(
            select(c.id, c.revision, c.payload).where(
                c.mailbox_id == mailbox, c.category == "employee"
            )
        )
        staff = {}
        counts = {}
        for key, revision, payload in rows:
            employee = Employee.model_validate_json(self.decrypt_secret(payload))
            if employee.active:
                staff[key] = (revision, employee)
                email = employee.email.casefold()
                counts[email] = counts.get(email, 0) + 1
        return staff, counts

    def payroll_roster(self, db, mailbox, month):
        staff, counts = self.payroll_staff(db, mailbox)
        items = []
        keys = {key: uuid5(key, "payslip:" + month) for key in staff}
        c = self.archive.c
        documents, statuses = {}, {}
        ids = list(keys.values())
        for start in range(0, len(ids), 400):
            group = ids[start : start + 400]
            for key, payload in db.execute(
                select(c.id, c.payload).where(
                    c.mailbox_id == mailbox, c.category == "document", c.id.in_(group)
                )
            ):
                documents[key] = Document.model_validate_json(
                    self.decrypt_secret(payload)
                )
            a = self.activity.c
            for marker, event in db.execute(
                select(a.id, a.event).where(
                    a.mailbox_id == mailbox,
                    a.id.in_([uuid5(k, "payroll-mail") for k in group]),
                )
            ):
                statuses[marker] = json.loads(self.decrypt_secret(event))["status"]
        for key, (revision, employee) in staff.items():
            doc = documents.get(keys[key])
            status = statuses.get(uuid5(keys[key], "payroll-mail"))
            if not status:
                status = "ready" if doc else "missing"
                if counts[employee.email.casefold()] > 1:
                    status = "shared email"
                elif doc and (
                    doc.party != employee.name or doc.company != employee.company
                ):
                    status = "profile mismatch"
            estimate = None
            blocked = None
            if not doc:
                if employee.paye_mode == "manual":
                    blocked = "Manual tax · generate individually"
                else:
                    try:
                        _, note, summary = payroll_lines(
                            employee, month, employee.salary, []
                        )
                        estimate = note + "\n" + summary
                    except HTTPException:
                        blocked = "PAYE rates unavailable for this month"
                    except ValueError:
                        blocked = "Check recurring amounts"
            items.append(
                dict(
                    estimate=estimate,
                    blocked=blocked,
                    employee_id=key,
                    revision=revision,
                    name=employee.name,
                    number=employee.number,
                    email=employee.email,
                    salary=employee.salary,
                    currency=employee.currency,
                    reference=doc.reference if doc else None,
                    status=status,
                )
            )
        return {"items": sorted(items, key=lambda row: row["number"])}

    def payroll_review(self, db, mailbox, payload, address):
        c = self.archive.c
        key = uuid5(payload.employee_id, "payslip:" + payload.month)
        employee_row = db.execute(
            select(c.revision, c.payload)
            .where(
                c.mailbox_id == mailbox,
                c.category == "employee",
                c.id == payload.employee_id,
            )
            .with_for_update()
        ).one_or_none()
        if not employee_row:
            raise HTTPException(404, "Employee unavailable")
        employee = Employee.model_validate_json(
            self.decrypt_secret(employee_row.payload)
        )
        doc = self.read(db, mailbox, key)["data"]
        if (
            not employee.active
            or employee_row.revision != payload.revision
            or not isinstance(doc, Document)
            or doc.kind != "payslip"
            or doc.detail != payload.month
            or doc.employee_id != payload.employee_id
            or doc.party != employee.name
            or doc.company != employee.company
        ):
            raise HTTPException(409, "Refresh payroll and check employee details")
        marker = uuid5(key, "payroll-mail")
        if db.scalar(select(self.activity.c.id).where(self.activity.c.id == marker)):
            raise HTTPException(
                409, "Already submitted. Check Sent before any manual resend."
            )
        proof = json.dumps(
            [
                "payroll.v1",
                str(mailbox),
                str(key),
                employee_row.revision,
                employee.email,
                self.hash_token(doc.model_dump_json()),
            ]
        )
        if isinstance(payload, PayrollDelivery):
            try:
                verified = self.decrypt_secret(payload.ticket) == proof
            except Exception:
                verified = False
            if (
                not verified
                or self.payroll_staff(db, mailbox)[1].get(employee.email.casefold())
                != 1
            ):
                raise HTTPException(
                    409, "Review the payslip and unique employee address again"
                )
        pdf = self.render(doc, address)
        if not isinstance(payload, PayrollDelivery):
            return dict(
                pdf_base64=pdf["pdf_base64"],
                summary=pdf["summary"],
                ticket=self.encrypt_secret(proof),
                email=employee.email,
                reference=doc.reference,
            )
        # Commit the claim before SMTP. A timeout must never silently replay a salary email.
        event = dict(
            document=str(key),
            revision=1,
            actor=str(mailbox),
            action="Payslip email submitted",
            status="unconfirmed",
            recipient=employee.email,
        )
        try:
            db.execute(
                self.activity.insert().values(
                    id=marker,
                    mailbox_id=mailbox,
                    recorded=datetime.now(timezone.utc),
                    event=self.encrypt_secret(json.dumps(event)),
                )
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(409, "Already submitted") from exc
        return marker, event, doc, pdf

    def payroll_sent(self, db, mailbox, marker, event):
        event.update(action="Payslip email sent", status="sent")
        db.execute(
            self.activity.update()
            .where(self.activity.c.id == marker, self.activity.c.mailbox_id == mailbox)
            .values(event=self.encrypt_secret(json.dumps(event)))
        )
        db.commit()
