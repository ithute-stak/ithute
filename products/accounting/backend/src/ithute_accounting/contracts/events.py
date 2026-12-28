"""Candidate events only. A membership alone never authorizes posting."""

from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, StrictInt, model_validator

from ..access.membership import Scope
from ..companies.model import Contract


class SourceEvent(Contract):
    version: Literal["1"]
    company_id: UUID
    source: Literal["accounting", "corporate_finance", "billing"]
    kind: Literal["invoice", "payment", "credit_note", "refund", "expense"]
    source_id: str = Field(pattern=r"^[A-Za-z0-9_.:/-]{1,160}$")
    occurred_at: AwareDatetime
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    gross_minor: StrictInt = Field(gt=0, le=9223372036854775807)
    tax_minor: StrictInt = Field(ge=0, le=9223372036854775807)

    @model_validator(mode="after")
    def totals(self):
        if self.tax_minor > self.gross_minor:
            raise ValueError("Tax exceeds gross amount")
        return self

    def key_for(self, scope: Scope) -> tuple[UUID, str, str, str]:
        if (
            self.company_id != scope.company.id
            or self.currency != scope.company.currency
        ):
            raise ValueError("Company or currency mismatch")
        return self.company_id, self.source, self.kind, self.source_id
