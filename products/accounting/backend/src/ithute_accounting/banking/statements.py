import csv
import io
import re
from datetime import date
from typing import Annotated
from uuid import UUID

from pydantic import Field, StrictInt, StringConstraints, model_validator

from ..companies.model import Contract
from ..ledger.models import Description
from ..persistence.models import Dates

Signed = Annotated[StrictInt, Field(ge=-(2**63 - 1), le=2**63 - 1)]


class BankRow(Contract):
    external_id: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)
    ]
    booked: date = Field(strict=True)
    amount_minor: Signed
    description: Description


class Statement(Dates):
    account_id: UUID
    currency: str = Field(pattern="^[A-Z]{3}$")
    reference: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]
    opening_minor: Signed
    closing_minor: Signed
    rows: tuple[BankRow, ...] = Field(max_length=5000)

    @model_validator(mode="after")
    def validate_totals(self):
        if len({r.external_id for r in self.rows}) != len(self.rows):
            raise ValueError("Repeated bank transaction identifier")
        if any(
            not r.amount_minor or not self.starts <= r.booked <= self.ends
            for r in self.rows
        ):
            raise ValueError("Check transaction dates and amounts")
        if (
            self.opening_minor + sum(r.amount_minor for r in self.rows)
            != self.closing_minor
        ):
            raise ValueError("Statement does not balance")
        return self

    @classmethod
    def from_csv(cls, content: bytes, **header):
        """Only accept an explicit signed minor-unit column. Never infer currency or scale."""
        if len(content) > 5_000_000:
            raise ValueError("Statement exceeds 5 MB")
        reader = csv.reader(
            io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True
        )
        rows = []
        try:
            if next(reader, None) != [
                "external_id",
                "booked",
                "amount_minor",
                "description",
            ]:
                raise ValueError("Unexpected bank columns")
            for line in reader:
                if len(line) != 4 or len(rows) >= 5000:
                    raise ValueError("Invalid row or statement too long")
                key, day, value, description = line
                if not re.fullmatch(r"-?[1-9][0-9]{0,18}", value) or not re.fullmatch(
                    r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day
                ):
                    raise ValueError("Use YYYY-MM-DD and signed integer minor units")
                rows.append(
                    BankRow(
                        external_id=key,
                        booked=date.fromisoformat(day),
                        amount_minor=int(value),
                        description=description,
                    )
                )
        except csv.Error as exc:
            raise ValueError("Invalid statement CSV") from exc
        return cls(rows=rows, **header)
