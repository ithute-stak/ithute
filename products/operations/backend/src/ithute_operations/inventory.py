"""Versionless additive contract for reviewed disabled inventory metadata.

This is a local registration only, not provisioning or a provider operation.
Reviewed values must already be canonical; never silently rewrite them.
"""
import re
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, UUID4, field_validator


class InventoryRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID4
    name: str = Field(min_length=2, max_length=120, strict=True)
    hostname: str = Field(min_length=3, max_length=253, strict=True)
    region: str = Field(min_length=2, max_length=80, strict=True)
    role: Literal["mail", "application", "database", "storage", "build", "backup"]

    @field_validator("name")
    @classmethod
    def name_canonical(cls, value):
        if value != value.strip() or not value.isprintable():
            raise ValueError("Use a printable, trimmed inventory name")
        return value

    @field_validator("hostname")
    @classmethod
    def hostname_canonical(cls, value):
        if not re.search(r"[a-z]", value) or any(
            not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
            for part in value.split(".")
        ):
            raise ValueError("Use a canonical ASCII hostname, not an IP or URL")
        return value

    @field_validator("region")
    @classmethod
    def region_canonical(cls, value):
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,78}[a-z0-9])", value):
            raise ValueError("Use a lowercase region identifier")
        return value
