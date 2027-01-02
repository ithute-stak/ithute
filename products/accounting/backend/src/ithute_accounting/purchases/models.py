from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import Field, StrictInt, model_validator

from ..companies.model import Contract
from ..contracts.trade import Amount, Item, Label, Party


class Supplier(Party):
    """Company supplier."""


class Header(Contract):
    reference: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,23}$")
    supplier_id: UUID
    supplier_reference: str | None = Field(
        default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,63}$"
    )
    issued: date = Field(strict=True)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class Purchase(Header):
    kind: Literal["order", "bill", "expense"]
    deadline: date | None = Field(default=None, strict=True)
    tax_bps: StrictInt = Field(ge=0, le=10000)
    items: tuple[Item, ...] = Field(min_length=1, max_length=50)
    order_id: UUID | None = None

    @model_validator(mode="after")
    def terms(self):
        if (self.deadline is not None and self.deadline < self.issued) or not any(
            item.unit_minor for item in self.items
        ):
            raise ValueError("Check the deadline and purchase value")
        if (self.kind == "expense") != (self.deadline is None):
            raise ValueError("Only orders and bills require a deadline")
        if (self.kind != "order") != (self.supplier_reference is not None):
            raise ValueError("Supply a supplier reference on bills and expenses")
        if self.kind != "bill" and self.order_id:
            raise ValueError("Only bills convert orders")
        return self


class Allocation(Contract):
    bill_id: UUID
    amount_minor: Amount


class Settlement(Header):
    kind: Literal["payment", "refund", "credit_note"]
    amount_minor: Amount
    allocations: tuple[Allocation, ...] = Field(min_length=1, max_length=200)
    payment_id: UUID | None = None
    detail: Label

    @model_validator(mode="after")
    def allocated(self):
        if (self.kind == "credit_note") != (self.supplier_reference is not None):
            raise ValueError("Supplier credit notes require the supplier reference")
        if (self.kind == "refund") != (self.payment_id is not None):
            raise ValueError("Refunds require an original payment")
        if self.kind == "credit_note" and len(self.allocations) != 1:
            raise ValueError("Issue a credit note against one bill")
        if len({a.bill_id for a in self.allocations}) != len(self.allocations):
            raise ValueError("Combine allocations to the same bill")
        if sum(a.amount_minor for a in self.allocations) != self.amount_minor:
            raise ValueError("The entire amount must be allocated")
        return self
