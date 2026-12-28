from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import Field, StrictInt, model_validator

from ..companies.model import Contract
from ..contracts.trade import Label


class Entry(Contract):
    code: str = Field(pattern=r"^[A-Z0-9_-]{1,32}$")
    name: Label


class Product(Entry):
    kind: Literal["stock", "service"] = "stock"
    costing: Literal["fifo", "average"] | None = None
    stock_account: UUID | None = None
    cogs_account: UUID | None = None
    variance_account: UUID | None = None
    reorder_level: StrictInt = Field(default=0, ge=0)

    @model_validator(mode="after")
    def check_accounts(self):
        fields = (
            self.costing,
            self.stock_account,
            self.cogs_account,
            self.variance_account,
        )
        if self.kind == "service":
            if any(fields) or self.reorder_level:
                raise ValueError("Services cannot hold stock")
        elif not all(fields):
            raise ValueError(
                "Select costing and stock, cost of sales and variance accounts"
            )
        return self


class StockMove(Contract):
    reference: str = Field(pattern=r"^[A-Z0-9_-]{1,48}$")
    kind: Literal["receipt", "issue", "transfer", "adjustment", "count"]
    product_id: UUID
    location_id: UUID
    destination_id: UUID | None = None
    day: date
    quantity: StrictInt
    expected: StrictInt | None = Field(default=None, ge=0)
    unit_minor: StrictInt | None = Field(default=None, ge=0)
    reason: Label

    @model_validator(mode="after")
    def validate_move(self):
        if (self.expected is not None) != (self.kind == "count") or (
            self.destination_id is not None
        ) != (self.kind == "transfer"):
            raise ValueError(
                "Expected quantity is for counts and destination is for transfers"
            )
        if self.kind == "count":
            if self.quantity < 0:
                raise ValueError("Invalid count")
        elif not self.quantity or (self.quantity < 0 and self.kind != "adjustment"):
            raise ValueError("Invalid movement quantity")
        incoming = self.kind in ("receipt", "adjustment", "count") and self.quantity > (
            self.expected or 0
        )
        if incoming != (self.unit_minor is not None):
            raise ValueError("Only new stock requires unit cost")
        return self
