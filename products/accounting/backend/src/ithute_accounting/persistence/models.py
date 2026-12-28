from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import Field

from ..companies.model import Contract


class Account(Contract):
    code: str = Field(pattern=r"^[A-Z0-9][A-Z0-9.-]{0,31}$")
    name: str = Field(min_length=1, max_length=160)
    kind: Literal["asset", "liability", "equity", "income", "expense"]
    parent_id: UUID | None = None


class Dates(Contract):
    starts: date = Field(strict=True)
    ends: date = Field(strict=True)

    def model_post_init(self, context):
        if self.ends < self.starts:
            raise ValueError("End date precedes start date")


class FiscalYear(Dates):
    id: UUID
    company_id: UUID


class Period(Dates):
    company_id: UUID
    id: UUID
    year_id: UUID
    closed: bool


class ChartEntry(Account):
    company_id: UUID
    id: UUID
