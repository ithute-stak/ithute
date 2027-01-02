"""Versioned exact local certificate-review intent; contains no provider credentials."""
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, UUID4


class RenewalIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID4
    domain_id: UUID
    tenant_id: UUID
    actor_id: UUID
    name: str = Field(min_length=4, max_length=253)
    dns_mode: Literal["external", "platform"]
    verified_at: str = Field(max_length=32, pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{6})?\+00:00$")
    zone_revision: int = Field(strict=True, ge=0, le=2147483647)
