from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

_DB_IDENT_RE = re.compile(r"^[a-z][a-z0-9_]{1,47}$")
_GIT_SCHEMES = ("https://", "ssh://", "git@")
_BRANCH_RE = re.compile(r"^[^\x00-\x20~^:?*\\]+$")


class HostingDatabaseCreate(BaseModel):
    engine: str = Field(pattern=r"^(postgresql|mysql)$")
    name: str = Field(min_length=2, max_length=48)
    project_id: UUID | None = None
    storage_mb: int = Field(default=1024, ge=128, le=102400)
    engine_version: str | None = Field(default=None, max_length=32)
    node_id: UUID | None = None


def _safe_db_name(value: str) -> str:
    name = re.sub(r"[^a-z0-9_]+", "_", value.strip().lower()).strip("_")[:48]
    if not _DB_IDENT_RE.fullmatch(name):
        raise HTTPException(
            status_code=422,
            detail="Database name must begin with a letter and contain only lowercase letters, numbers and underscores",
        )
    return name


def _safe_git_source(repository_url: str, branch: str) -> tuple[str, str]:
    repository_url = repository_url.strip()
    branch = branch.strip()
    if not repository_url.startswith(_GIT_SCHEMES):
        raise HTTPException(
            status_code=422, detail="Repository URL must use HTTPS or SSH Git transport"
        )
    if repository_url.startswith(("https://", "ssh://")):
        parsed = urlsplit(repository_url)
        if not parsed.hostname:
            raise HTTPException(
                status_code=422, detail="Repository URL must contain a valid host"
            )
        if parsed.password is not None or (
            repository_url.startswith("https://") and parsed.username is not None
        ):
            raise HTTPException(
                status_code=422,
                detail="Do not embed Git credentials in the repository URL; use an encrypted deployment credential",
            )
    elif not re.fullmatch(r"git@[A-Za-z0-9.-]+:[A-Za-z0-9._~/-]+", repository_url):
        raise HTTPException(status_code=422, detail="Invalid SSH Git repository URL")
    if (
        not branch
        or not _BRANCH_RE.fullmatch(branch)
        or branch.startswith("-")
        or branch.endswith((".", "/"))
        or ".." in branch
        or "//" in branch
    ):
        raise HTTPException(status_code=422, detail="Invalid Git branch name")
    return repository_url, branch


def _db_out(row) -> dict:
    return {
        "id": str(row.id),
        "tenant_id": str(row.tenant_id),
        "project_id": str(row.project_id) if row.project_id else None,
        "node_id": str(row.node_id) if row.node_id else None,
        "engine": row.engine,
        "engine_version": row.engine_version,
        "database_name": row.database_name,
        "username": row.username,
        "host": row.internal_host,
        "port": row.internal_port,
        "storage_mb": row.storage_mb,
        "status": row.status,
        "operation": row.operation,
        "failure_message": row.failure_message,
        "claimed_at": row.claimed_at.isoformat() if row.claimed_at else None,
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@dataclass(frozen=True)
class Databases:
    model: type
    allowed: Callable
    project: Callable
    place: Callable
    encrypt: Callable
    allocate: Callable
    audit: Callable

    def create(self, db, tenant_id, payload, current):
        allowed, reason, _ = self.allowed(db, tenant_id, payload.storage_mb)
        if not allowed:
            raise HTTPException(status_code=402, detail=reason)
        project = (
            self.project(db, tenant_id, payload.project_id)
            if payload.project_id
            else None
        )
        if payload.node_id is not None and not current.is_platform_owner:
            raise HTTPException(
                status_code=403,
                detail="Only the platform owner can override automatic database placement",
            )
        if project is not None and project.node_id is not None:
            if payload.node_id is not None and payload.node_id != project.node_id:
                raise HTTPException(
                    status_code=409,
                    detail="A project database must remain on the same hosting node as its application",
                )
            node, placement = self.place(
                db,
                workload="database",
                storage_mb=payload.storage_mb,
                database_engine=payload.engine,
                preferred_node_id=project.node_id,
                tenant_id=tenant_id,
            )
            placement_mode = "project_colocation"
        else:
            node, placement = self.place(
                db,
                workload="database",
                storage_mb=payload.storage_mb,
                database_engine=payload.engine,
                preferred_node_id=payload.node_id
                if current.is_platform_owner
                else None,
                tenant_id=tenant_id,
            )
            placement_mode = "manual_override" if payload.node_id else "automatic"
        database_name = _safe_db_name(payload.name)
        duplicate = db.scalar(
            select(self.model.id).where(
                self.model.tenant_id == tenant_id,
                self.model.engine == payload.engine,
                self.model.database_name == database_name,
            )
        )
        if duplicate is not None:
            raise HTTPException(
                status_code=409,
                detail="A database with this name and engine already exists",
            )

        suffix = secrets.token_hex(4)
        username = f"ith_{database_name[:32]}_{suffix}"[:63]
        raw_password = secrets.token_urlsafe(32)
        row = self.model(
            tenant_id=tenant_id,
            project_id=project.id if project else None,
            node_id=node.id,
            engine=payload.engine,
            engine_version=payload.engine_version,
            database_name=database_name,
            username=username,
            encrypted_password=self.encrypt(raw_password),
            pending_encrypted_password=None,
            internal_host=None,
            internal_port=5432 if payload.engine == "postgresql" else 3306,
            storage_mb=payload.storage_mb,
            status="queued",
            operation="provision",
            created_by_user_id=current.id,
        )
        db.add(row)
        db.flush()
        if placement["infrastructure_server_id"]:
            self.allocate(
                db,
                tenant_id=tenant_id,
                server_id=UUID(placement["infrastructure_server_id"]),
                actor_user_id=current.id,
            )
        self.audit(
            db,
            current,
            tenant_id,
            "hosting.database.create",
            "hosting_database",
            row.id,
            {
                "engine": row.engine,
                "database_name": row.database_name,
                "project_id": str(row.project_id) if row.project_id else None,
                "node_id": str(node.id),
                "storage_mb": row.storage_mb,
                "placement_mode": placement_mode,
                "placement_score": placement["score"],
                "placement_server_id": placement["infrastructure_server_id"],
            },
        )
        db.commit()
        db.refresh(row)
        result = _db_out(row)
        result["password"] = raw_password
        result["credential_warning"] = (
            "The generated password is returned only on creation. Store it securely; Ithute keeps only an encrypted copy."
        )
        return result
