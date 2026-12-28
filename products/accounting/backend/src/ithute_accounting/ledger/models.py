from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StrictBool, StrictInt, StringConstraints, model_validator

from ..companies.model import Contract

Minor = Annotated[StrictInt, Field(ge=0, le=9223372036854775807)]
Description = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
]


class Line(Contract):
    account_id: UUID
    debit_minor: Minor = 0
    credit_minor: Minor = 0

    @model_validator(mode="after")
    def validate_side(self):
        if bool(self.debit_minor) == bool(self.credit_minor):
            raise ValueError("Supply exactly one positive debit or credit")
        return self


class Header(Contract):
    reference: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)
    ]
    description: Description
    posted_on: date = Field(strict=True)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class Journal(Header):
    kind: Literal["manual", "opening"] = "manual"
    lines: tuple[Line, ...] = Field(min_length=2, max_length=500)

    @model_validator(mode="after")
    def balanced(self):
        if len({line.account_id for line in self.lines}) < 2:
            raise ValueError("Use at least two accounts")
        if sum(line.debit_minor - line.credit_minor for line in self.lines):
            raise ValueError("Debits and credits must balance")
        return self


class Reversal(Header):
    reversal_of: UUID
    kind: Literal["reversal"] = "reversal"


class Rule(Contract):
    source: Literal["accounting", "corporate_finance", "billing", "purchases"]
    kind: Literal["invoice", "payment", "credit_note", "refund", "expense", "bill"]
    debit: UUID
    credit: UUID
    tax: UUID | None = None
    enabled: StrictBool = False

    @model_validator(mode="after")
    def accounts(self):
        if (self.kind == "bill" and self.source != "purchases") or (
            self.kind == "invoice" and self.source == "purchases"
        ):
            raise ValueError("Use bills for purchases and invoices for sales")
        if self.debit == self.credit or self.tax in (self.debit, self.credit):
            raise ValueError("Use distinct accounts")
        if self.tax and self.kind in ("payment", "refund"):
            raise ValueError("Cash movements cannot recognize tax again")
        return self
