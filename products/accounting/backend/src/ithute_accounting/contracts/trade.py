"""Shared trading-party and priced line contracts."""

from typing import Annotated
from uuid import UUID

from pydantic import Field, StrictInt, StringConstraints, model_validator

from ..companies.model import Contract

Label = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=100,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
Amount = Annotated[StrictInt, Field(gt=0, le=9223372036854775807)]


class Party(Contract):
    code: str = Field(pattern=r"^[A-Z0-9_-]{1,32}$")
    name: Label
    email: str | None = Field(
        default=None, max_length=254, pattern=r"^[^@\s]+@[^@\s]+$"
    )


class Item(Contract):
    description: Label
    quantity: StrictInt = Field(ge=1, le=99999)
    unit_minor: StrictInt = Field(ge=0, le=99999999999)
    product_id: UUID | None = None
    location_id: UUID | None = None

    @model_validator(mode="after")
    def product_location(self):
        if self.location_id and not self.product_id:
            raise ValueError("A location needs a product")
        return self
