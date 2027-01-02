"""Exact, versioned local IPv4 draft replacement and historical receipt contract."""
from ipaddress import IPv4Address
import re
from uuid import UUID

from pydantic import BaseModel, Field, UUID4, field_validator, model_validator

_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def canonical(value):
    labels = value.split(".")
    return (4 <= len(value) <= 253 and len(labels) >= 2
            and len(labels[-1]) >= 2 and not labels[-1].isdigit()
            and all(_LABEL.fullmatch(label) for label in labels))


def distinct_ipv4(values):
    if len(set(values)) != len(values) or any(
        len(value) > 15 or str(IPv4Address(value)) != value for value in values
    ):
        raise ValueError("Distinct canonical IPv4 addresses required")
    return values


class AddressReplacementReview(BaseModel, extra="forbid"):
    request_id: UUID4
    tenant_id: UUID
    actor_id: UUID
    domain_id: UUID
    domain: str = Field(min_length=4, max_length=253)
    name: str = Field(min_length=4, max_length=253)
    revision: int = Field(strict=True, ge=0, lt=2147483647)
    ttl: int = Field(strict=True, ge=60, le=86400)
    previous: list[str] = Field(min_length=1, max_length=100)

    @field_validator("domain", "name")
    @classmethod
    def canonical_name(cls, value):
        if not canonical(value):
            raise ValueError("Canonical full name required")
        return value

    @field_validator("previous")
    @classmethod
    def old_addresses(cls, values):
        return distinct_ipv4(values)

    @model_validator(mode="after")
    def in_zone(self):
        if self.name != self.domain and not self.name.endswith("." + self.domain):
            raise ValueError("Host outside the selected zone")
        return self


class AddressReplacement(BaseModel, extra="forbid"):
    review: AddressReplacementReview
    addresses: list[str] = Field(min_length=1, max_length=8)

    @field_validator("addresses")
    @classmethod
    def new_addresses(cls, values):
        return distinct_ipv4(values)

    @model_validator(mode="after")
    def changed(self):
        if set(self.addresses) == set(self.review.previous):
            raise ValueError("Choose a different address set")
        return self


class AddressReplacementReceipt(AddressReplacement):
    revision: int = Field(strict=True, ge=1, le=2147483647)
    published: bool = Field(strict=True)

    @model_validator(mode="after")
    def exact_result(self):
        if self.published or self.revision != self.review.revision + 1:
            raise ValueError("Invalid unpublished replacement receipt")
        return self
