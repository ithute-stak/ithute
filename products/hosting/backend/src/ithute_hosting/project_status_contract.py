"""Versioned-by-route, exact local status review fields."""
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, UUID4

Status = Literal["configured", "suspended"]
class StatusReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID4
    project_id: UUID
    tenant_id: UUID
    actor_id: UUID
    node_id: UUID
    domain_id: UUID | None
    name: str = Field(min_length=1, max_length=160)
    slug: str = Field(min_length=1, max_length=100)
    runtime: str = Field(min_length=1, max_length=32)
    hostname: str | None
    storage_mb: int = Field(strict=True, gt=0)
    memory_mb: int = Field(strict=True, gt=0)
    cpu_millicores: int = Field(strict=True, gt=0)
    pid_limit: int = Field(strict=True, gt=0)
    status: Status
    target_status: Status
    updated_at: str
    history_count: int = Field(strict=True, ge=1)

