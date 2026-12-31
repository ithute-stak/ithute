from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

ALLOWED_RUNTIMES = {
    "static",
    "node",
    "python",
    "php",
    "dotnet",
    "java",
    "go",
    "ruby",
    "rust",
    "dockerfile",
}
HOSTING_RULES = [
    "Hosted projects run in Ithute-managed isolated workloads. Customers do not receive root, host SSH, Docker socket, or privileged-container access.",
    "Every project is limited by its package storage, memory, CPU and process allocation; attempting to bypass those limits is prohibited.",
    "Only the Ithute edge proxy may publish customer applications to the Internet. Project workloads may not bind arbitrary public host ports.",
    "Application source must be built by an approved isolated build pipeline. Customer build scripts are not executed with unrestricted access on the production host.",
    "Workloads must run as a non-root application user where the runtime supports it and may write only to storage explicitly allocated to that project.",
    "Crypto-mining, malware, spam, credential theft, open proxies/VPN relays, port scanning and deliberate resource-exhaustion workloads are prohibited.",
    "Databases and secrets must use project-scoped credentials. Control-plane, host, mail, DNS and other tenants' credentials may never be embedded in a hosted project.",
    "Direct outbound bulk SMTP is not part of application hosting. Applications that send email must use an approved Ithute mail/transactional-email path and its limits.",
    "A custom hostname must belong to a verified domain owned by the same organization before Ithute can route public traffic to the project.",
    "Ithute may suspend a workload that threatens platform availability or violates these hosting rules; data removal remains a separate explicit operation.",
]

_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,98}[a-z0-9])?$")


class HostingProjectCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    slug: str | None = Field(default=None, max_length=100)
    runtime: str = Field(
        pattern=r"^(static|node|python|php|dotnet|java|go|ruby|rust|dockerfile)$"
    )
    source_repository: str | None = Field(default=None, max_length=1000)
    source_branch: str = Field(default="main", min_length=1, max_length=160)
    domain_id: UUID | None = None
    hostname: str | None = Field(default=None, max_length=253)
    container_port: int = Field(default=8080, ge=1024, le=65535)
    health_path: str = Field(default="/", min_length=1, max_length=500)
    storage_mb: int = Field(default=1024, ge=128, le=10240)
    memory_mb: int = Field(default=512, ge=128, le=8192)
    cpu_millicores: int = Field(default=500, ge=100, le=4000)
    pid_limit: int = Field(default=128, ge=32, le=2048)
    accept_hosting_rules: bool
    node_id: UUID | None = None
    preferred_region: str | None = Field(default=None, max_length=80)


class HostingProjectUpdate(BaseModel):
    source_repository: str | None = Field(default=None, max_length=1000)
    source_branch: str | None = Field(default=None, min_length=1, max_length=160)
    health_path: str | None = Field(default=None, min_length=1, max_length=500)
    container_port: int | None = Field(default=None, ge=1024, le=65535)
    status: str | None = Field(default=None, pattern=r"^(configured|suspended)$")


def _slug(value: str) -> str:
    candidate = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")[:100]
    if not candidate or not _SLUG_RE.fullmatch(candidate):
        raise HTTPException(status_code=422, detail="Invalid project slug")
    return candidate


def _normalize_hostname(value: str) -> str:
    host = value.strip().rstrip(".").lower()
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise HTTPException(status_code=422, detail="Invalid project hostname") from exc
    if (
        len(host) > 253
        or not host
        or any(not label or len(label) > 63 for label in host.split("."))
    ):
        raise HTTPException(status_code=422, detail="Invalid project hostname")
    return host


def _project_out(project) -> dict:
    return {
        "id": str(project.id),
        "tenant_id": str(project.tenant_id),
        "node_id": str(project.node_id) if project.node_id else None,
        "domain_id": str(project.domain_id) if project.domain_id else None,
        "name": project.name,
        "slug": project.slug,
        "hostname": project.hostname,
        "runtime": project.runtime,
        "source_repository": project.source_repository,
        "source_branch": project.source_branch,
        "container_port": project.container_port,
        "health_path": project.health_path,
        "storage_mb": project.storage_mb,
        "memory_mb": project.memory_mb,
        "cpu_millicores": project.cpu_millicores,
        "pid_limit": project.pid_limit,
        "status": project.status,
        "failover_policy": project.failover_policy,
        "rules_version": project.rules_version,
        "rules_accepted_at": project.rules_accepted_at.isoformat(),
        "created_at": project.created_at.isoformat() if project.created_at else None,
        "updated_at": project.updated_at.isoformat() if project.updated_at else None,
        "isolation": {
            "root_access": False,
            "host_ssh": False,
            "docker_socket": False,
            "privileged": False,
            "public_host_ports": False,
            "ingress": "Ithute edge proxy only",
            "build_policy": "approved isolated builder only",
        },
    }


@dataclass(frozen=True)
class Projects:
    model: type
    rules_version: str
    subscription_plan: Callable
    entitlement: Callable
    verified_domain: Callable
    place: Callable
    allocate: Callable
    audit: Callable
    validate_update: Callable | None = None

    def listing(self, db, tenant_id):
        rows = db.scalars(
            select(self.model)
            .where(self.model.tenant_id == tenant_id)
            .order_by(self.model.created_at.desc())
        ).all()
        return {"items": [_project_out(row) for row in rows]}

    def create(self, db, tenant_id, payload, current):
        if not payload.accept_hosting_rules:
            raise HTTPException(
                status_code=422,
                detail="You must accept the current Ithute hosting rules before creating a hosted project",
            )
        if payload.runtime not in ALLOWED_RUNTIMES:
            raise HTTPException(status_code=422, detail="Unsupported hosting runtime")
        if (
            not payload.health_path.startswith("/")
            or "\r" in payload.health_path
            or "\n" in payload.health_path
        ):
            raise HTTPException(status_code=422, detail="Health path must start with /")

        _, plan = self.subscription_plan(db, tenant_id)
        requested_bytes = payload.storage_mb * 1024 * 1024
        decision = self.entitlement(
            db, tenant_id, plan, requested_storage_bytes=requested_bytes
        )
        if not decision["allowed"]:
            raise HTTPException(
                status_code=402,
                detail=f"Hosting package limit reached: {decision['reason']}",
            )
        if payload.memory_mb > plan.hosting_memory_mb_per_project:
            raise HTTPException(
                status_code=422,
                detail="Requested memory exceeds this package's per-project limit",
            )
        if payload.cpu_millicores > plan.hosting_cpu_millicores_per_project:
            raise HTTPException(
                status_code=422,
                detail="Requested CPU exceeds this package's per-project limit",
            )
        if payload.pid_limit > plan.hosting_pids_per_project:
            raise HTTPException(
                status_code=422,
                detail="Requested process limit exceeds this package's per-project limit",
            )

        domain = None
        hostname = None
        if payload.domain_id is not None:
            domain = self.verified_domain(db, tenant_id, payload.domain_id)
            if domain.id != payload.domain_id or domain.tenant_id != tenant_id:
                raise HTTPException(
                    404, "Hosting domain not found in this organization"
                )
            hostname = _normalize_hostname(payload.hostname or domain.ascii_name)
            zone = domain.ascii_name.rstrip(".").lower()
            if hostname != zone and not hostname.endswith("." + zone):
                raise HTTPException(
                    status_code=422,
                    detail="Project hostname must be inside the selected organization domain",
                )
        elif payload.hostname:
            raise HTTPException(
                status_code=422,
                detail="Select a verified domain before assigning a public hostname",
            )

        project_slug = _slug(payload.slug or payload.name)
        if (
            db.scalar(
                select(self.model.id).where(
                    self.model.tenant_id == tenant_id, self.model.slug == project_slug
                )
            )
            is not None
        ):
            raise HTTPException(
                status_code=409,
                detail="A hosted project with this slug already exists in the organization",
            )
        if (
            hostname
            and db.scalar(select(self.model.id).where(self.model.hostname == hostname))
            is not None
        ):
            raise HTTPException(
                status_code=409,
                detail="This public hostname is already assigned to another hosted project",
            )

        preferred_node_id = payload.node_id if current.is_platform_owner else None
        if payload.node_id is not None and not current.is_platform_owner:
            raise HTTPException(
                status_code=403,
                detail="Only the platform owner can override automatic workload placement",
            )
        node, placement = self.place(
            db,
            workload="application",
            storage_mb=payload.storage_mb,
            memory_mb=payload.memory_mb,
            cpu_millicores=payload.cpu_millicores,
            preferred_node_id=preferred_node_id,
            preferred_region=payload.preferred_region,
            tenant_id=tenant_id,
        )
        now = datetime.now(timezone.utc)
        project = self.model(
            tenant_id=tenant_id,
            node_id=node.id,
            domain_id=domain.id if domain else None,
            name=payload.name.strip(),
            slug=project_slug,
            hostname=hostname,
            runtime=payload.runtime,
            source_repository=payload.source_repository.strip()
            if payload.source_repository
            else None,
            source_branch=payload.source_branch.strip(),
            container_port=payload.container_port,
            health_path=payload.health_path,
            storage_mb=payload.storage_mb,
            memory_mb=payload.memory_mb,
            cpu_millicores=payload.cpu_millicores,
            pid_limit=payload.pid_limit,
            status="configured",
            rules_version=self.rules_version,
            rules_accepted_at=now,
            rules_accepted_by_user_id=current.id,
            created_by_user_id=current.id,
        )
        db.add(project)
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(
                status_code=409, detail="Project slug or hostname is already in use"
            ) from exc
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
            "hosting.project.create",
            "hosting_project",
            str(project.id),
            tenant_id=tenant_id,
            metadata={
                "runtime": project.runtime,
                "node_id": str(node.id),
                "storage_mb": project.storage_mb,
                "memory_mb": project.memory_mb,
                "cpu_millicores": project.cpu_millicores,
                "rules_version": project.rules_version,
                "placement_mode": "manual_override"
                if preferred_node_id
                else "automatic",
                "placement_score": placement["score"],
                "placement_server_id": placement["infrastructure_server_id"],
                "placement_preferred_region": payload.preferred_region,
                "placement_region": placement["location"]["server_region"],
                "placement_region_match": placement["location"]["region_match"],
            },
        )
        db.commit()
        db.refresh(project)
        return _project_out(project)

    def update(self, db, tenant_id, project_id, payload, current):
        query = select(self.model).where(
            self.model.id == project_id, self.model.tenant_id == tenant_id
        )
        if self.validate_update is not None:
            query = query.with_for_update().execution_options(populate_existing=True)
        project = db.scalar(query)
        if project is None:
            raise HTTPException(status_code=404, detail="Hosted project not found")
        changes = payload.model_dump(exclude_unset=True)
        # Omitted settings retain their values; only the optional repository
        # may be explicitly cleared. Apply the HTTP contract to service callers.
        if any(
            value is None and key != "source_repository"
            for key, value in changes.items()
        ):
            raise HTTPException(status_code=422, detail="Missing setting")
        if self.validate_update is not None:
            self.validate_update(db, tenant_id, project, changes)
        if "health_path" in changes and (
            not changes["health_path"].startswith("/")
            or "\r" in changes["health_path"]
            or "\n" in changes["health_path"]
        ):
            raise HTTPException(status_code=422, detail="Health path must start with /")
        for key, value in changes.items():
            if key == "source_repository" and value is not None:
                value = value.strip()
            if key == "source_branch" and value is not None:
                value = value.strip()
            setattr(project, key, value)
        self.audit(
            db,
            current,
            "hosting.project.update",
            "hosting_project",
            str(project.id),
            tenant_id=tenant_id,
            metadata={"changed_fields": sorted(changes)},
        )
        db.commit()
        db.refresh(project)
        return _project_out(project)
