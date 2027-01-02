from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import Field, StrictInt, model_validator

from ..companies.model import Contract
from ..contracts.trade import Amount, Item, Label, Party


class Customer(Party):
    """Company customer."""


class Header(Contract):
    reference: str = Field(pattern=r"^[A-Za-z0-9_-]{1,24}$")
    customer_id: UUID
    issued: date = Field(strict=True)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class Sale(Header):
    kind: Literal["quotation", "invoice"]
    deadline: date = Field(strict=True)
    tax_bps: StrictInt = Field(ge=0, le=10000)
    items: tuple[Item, ...] = Field(min_length=1, max_length=50)
    quote_id: UUID | None = None

    @model_validator(mode="after")
    def terms(self):
        if self.deadline < self.issued or not any(
            item.unit_minor for item in self.items
        ):
            raise ValueError("Check the deadline and sale value")
        if self.kind == "quotation" and self.quote_id:
            raise ValueError("Only invoices convert quotations")
        return self


class Allocation(Contract):
    invoice_id: UUID
    amount_minor: Amount


class Settlement(Header):
    kind: Literal["payment", "refund", "credit_note"]
    amount_minor: Amount
    allocations: tuple[Allocation, ...] = Field(min_length=1, max_length=200)
    payment_id: UUID | None = None
    detail: Label

    @model_validator(mode="after")
    def allocated(self):
        if (self.kind == "refund") != (self.payment_id is not None):
            raise ValueError("Refunds require an original payment")
        if self.kind == "credit_note" and len(self.allocations) != 1:
            raise ValueError("Issue a credit note against one invoice")
        if len({a.invoice_id for a in self.allocations}) != len(self.allocations):
            raise ValueError("Combine allocations to the same invoice")
        if sum(a.amount_minor for a in self.allocations) != self.amount_minor:
            raise ValueError("The entire amount must be allocated")
        return self
