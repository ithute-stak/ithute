import re
import json
from datetime import datetime, timezone, timedelta
from fastapi import HTTPException
from pydantic import BaseModel, Field

ALLOWED_ROLES = {"mail", "application", "database", "storage", "build", "backup"}
ALLOWED_STATUSES = {"active", "maintenance", "disabled"}
HEARTBEAT_GRACE_SECONDS = 180
AGENT_COMMAND_KINDS = {
    "agent.ping",
    "service.restart",
    "service.start",
    "service.stop",
    "container.restart",
    "container.start",
    "container.stop",
}
AGENT_SERVICE_RE = re.compile(r"^[A-Za-z0-9@_.:-]+(?:\.service)?$")
AGENT_CONTAINER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
AGENT_BLOCKED_SERVICES = {
    "ssh",
    "sshd",
    "ssh.service",
    "sshd.service",
    "networking",
    "networking.service",
    "systemd-networkd",
    "systemd-networkd.service",
    "ufw",
    "ufw.service",
    "firewalld",
    "firewalld.service",
}


class InfrastructureServerCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    hostname: str = Field(min_length=3, max_length=253)
    public_ip: str | None = Field(default=None, max_length=64)
    region: str = Field(default="lesotho", min_length=2, max_length=80)
    provider: str | None = Field(default=None, max_length=80)
    roles: list[str] = Field(
        default_factory=lambda: ["application"], min_length=1, max_length=6
    )
    notes: str | None = Field(default=None, max_length=2000)


class InfrastructureAgentHeartbeat(BaseModel):
    version: str = Field(min_length=1, max_length=80)
    os_name: str | None = Field(default=None, max_length=160)
    kernel_version: str | None = Field(default=None, max_length=160)
    uptime_seconds: int | None = Field(default=None, ge=0)
    telemetry: dict = Field(default_factory=dict)
    capabilities: dict = Field(default_factory=dict)


class InfrastructureAgentCommandCreate(BaseModel):
    kind: str = Field(min_length=1, max_length=64)
    payload: dict = Field(default_factory=dict)


class InfrastructureAgentCommandResult(BaseModel):
    ok: bool
    result: dict = Field(default_factory=dict)
    error: str | None = Field(default=None, max_length=8000)


class InfrastructureServerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    public_ip: str | None = Field(default=None, max_length=64)
    region: str | None = Field(default=None, min_length=2, max_length=80)
    provider: str | None = Field(default=None, max_length=80)
    roles: list[str] | None = Field(default=None, min_length=1, max_length=6)
    status: str | None = Field(default=None, pattern=r"^(active|maintenance|disabled)$")
    notes: str | None = Field(default=None, max_length=2000)
    cpu_alert_percent: int | None = Field(default=None, ge=50, le=100)
    memory_alert_percent: int | None = Field(default=None, ge=50, le=100)
    disk_alert_percent: int | None = Field(default=None, ge=50, le=100)
    offline_alert_minutes: int | None = Field(default=None, ge=2, le=1440)


def _hostname(value: str) -> str:
    host = value.strip().rstrip(".").lower()
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise HTTPException(status_code=422, detail="Invalid server hostname") from exc
    if (
        len(host) > 253
        or not host
        or any(not part or len(part) > 63 for part in host.split("."))
    ):
        raise HTTPException(status_code=422, detail="Invalid server hostname")
    return host


def _roles(values: list[str]) -> list[str]:
    roles = sorted(
        {str(value).strip().lower() for value in values if str(value).strip()}
    )
    invalid = [value for value in roles if value not in ALLOWED_ROLES]
    if invalid:
        raise HTTPException(
            status_code=422, detail=f"Unsupported server roles: {', '.join(invalid)}"
        )
    if not roles:
        raise HTTPException(status_code=422, detail="Select at least one server role")
    return roles


def _json_roles(raw: str) -> list[str]:
    try:
        value = json.loads(raw or "[]")
    except (TypeError, ValueError, json.JSONDecodeError):
        value = []
    return sorted({str(item) for item in value if str(item) in ALLOWED_ROLES})


def _validated_agent_command(kind: str, payload: dict) -> tuple[str, dict]:
    normalized_kind = kind.strip().lower()
    if normalized_kind not in AGENT_COMMAND_KINDS:
        raise HTTPException(
            status_code=422,
            detail="Unsupported structured infrastructure-agent command",
        )
    if normalized_kind == "agent.ping":
        return normalized_kind, {}
    if normalized_kind.startswith("service."):
        unit = str(payload.get("unit") or "").strip()
        if not AGENT_SERVICE_RE.fullmatch(unit):
            raise HTTPException(status_code=422, detail="Invalid systemd service")
        normalized_unit = unit if unit.endswith(".service") else f"{unit}.service"
        if unit in AGENT_BLOCKED_SERVICES or normalized_unit in AGENT_BLOCKED_SERVICES:
            raise HTTPException(
                status_code=409,
                detail="Connectivity-critical services are blocked from agent actions",
            )
        return normalized_kind, {"unit": normalized_unit}
    container = str(payload.get("container") or "").strip()
    if not AGENT_CONTAINER_RE.fullmatch(container):
        raise HTTPException(
            status_code=422, detail="Invalid Docker container name or id"
        )
    return normalized_kind, {"container": container}


def _fresh(value: datetime | None) -> bool:
    if value is None:
        return False
    now = datetime.now(timezone.utc)
    current = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return current >= now - timedelta(seconds=HEARTBEAT_GRACE_SECONDS)


def _number(value) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _telemetry_values(payload: dict) -> dict:
    cpu = payload.get("cpu") if isinstance(payload.get("cpu"), dict) else {}
    memory = payload.get("memory") if isinstance(payload.get("memory"), dict) else {}
    docker = payload.get("docker") if isinstance(payload.get("docker"), dict) else {}
    disks = payload.get("disks") if isinstance(payload.get("disks"), list) else []
    disk_values = [
        _number(item.get("used_percent"))
        for item in disks
        if isinstance(item, dict) and _number(item.get("used_percent")) is not None
    ]
    return {
        "cpu_percent": _number(cpu.get("used_percent")),
        "memory_percent": _number(memory.get("used_percent")),
        "disk_percent": max(disk_values) if disk_values else None,
        "load_1m": _number(cpu.get("load_1m")),
        "docker_running": int(docker.get("containers_running") or 0)
        if docker
        else None,
        "docker_total": int(docker.get("containers_total") or 0) if docker else None,
    }


def _current_alerts(server, agent) -> list[dict]:
    alerts: list[dict] = []
    now = datetime.now(timezone.utc)
    if agent is None:
        return [
            {
                "code": "agent_missing",
                "severity": "warning",
                "message": "Server agent is not configured.",
            }
        ]
    seen = (
        agent.last_seen_at
        if agent.last_seen_at and agent.last_seen_at.tzinfo
        else (
            agent.last_seen_at.replace(tzinfo=timezone.utc)
            if agent.last_seen_at
            else None
        )
    )
    if seen is None or now - seen > timedelta(
        minutes=max(2, server.offline_alert_minutes)
    ):
        alerts.append(
            {
                "code": "agent_offline",
                "severity": "critical",
                "message": f"No server heartbeat within {server.offline_alert_minutes} minutes.",
            }
        )
    try:
        telemetry = json.loads(agent.telemetry_json or "{}")
    except (TypeError, ValueError, json.JSONDecodeError):
        telemetry = {}
    values = _telemetry_values(telemetry)
    if (
        values["cpu_percent"] is not None
        and values["cpu_percent"] >= server.cpu_alert_percent
    ):
        alerts.append(
            {
                "code": "cpu_high",
                "severity": "warning",
                "message": f"CPU usage is {values['cpu_percent']:.1f}% (threshold {server.cpu_alert_percent}%).",
            }
        )
    if (
        values["memory_percent"] is not None
        and values["memory_percent"] >= server.memory_alert_percent
    ):
        alerts.append(
            {
                "code": "memory_high",
                "severity": "warning",
                "message": f"RAM usage is {values['memory_percent']:.1f}% (threshold {server.memory_alert_percent}%).",
            }
        )
    if (
        values["disk_percent"] is not None
        and values["disk_percent"] >= server.disk_alert_percent
    ):
        alerts.append(
            {
                "code": "disk_pressure",
                "severity": "critical",
                "message": f"Disk usage reached {values['disk_percent']:.1f}% (threshold {server.disk_alert_percent}%).",
            }
        )
    docker = (
        telemetry.get("docker") if isinstance(telemetry.get("docker"), dict) else {}
    )
    if (
        "application" in _json_roles(server.roles_json)
        and docker.get("installed")
        and not docker.get("reachable")
    ):
        alerts.append(
            {
                "code": "docker_unavailable",
                "severity": "critical",
                "message": "Docker is installed but the daemon is not reachable.",
            }
        )
    return alerts


def _network_probe_targets(server) -> list[dict]:
    host = (server.public_ip or server.hostname or "").strip()
    if not host or server.status == "disabled":
        return []
    roles = set(_json_roles(server.roles_json))
    targets: list[dict] = []
    if "mail" in roles:
        targets.extend(
            [
                {
                    "id": f"{server.id}:smtp",
                    "host": host,
                    "port": 25,
                    "timeout_ms": 1500,
                },
                {
                    "id": f"{server.id}:imaps",
                    "host": host,
                    "port": 993,
                    "timeout_ms": 1500,
                },
            ]
        )
    if "application" in roles:
        targets.append(
            {"id": f"{server.id}:https", "host": host, "port": 443, "timeout_ms": 1500}
        )
    return targets


def readiness(
    server,
    agent,
    server_view,
    latest_containers,
    network,
    latest_security,
    capabilities,
    routing_status,
):
    checks = [
        {
            "key": "agent",
            "weight": 20,
            "passed": bool(agent and _fresh(agent.last_seen_at)),
            "detail": "Physical server agent heartbeat is fresh.",
        },
        {
            "key": "workload_health",
            "weight": 20,
            "passed": server_view["health"] in {"healthy", "registered"},
            "detail": f"Derived server health is {server_view['health']}.",
        },
        {
            "key": "container_drift",
            "weight": 15,
            "passed": bool(
                latest_containers and latest_containers.drift_status == "healthy"
            ),
            "detail": (
                "Managed container inventory matches Ithute assignments."
                if latest_containers and latest_containers.drift_status == "healthy"
                else "Container inventory is missing or has drift."
            ),
        },
        {
            "key": "network",
            "weight": 15,
            "passed": bool(network["reachable"]),
            "detail": f"{network['checked']} role-aware network probes checked by {network['engine']}.",
        },
        {
            "key": "security",
            "weight": 20,
            "passed": bool(latest_security and latest_security.score >= 80),
            "detail": (
                f"Host security score {latest_security.score}/100 ({latest_security.posture})."
                if latest_security
                else "No host security snapshot has been reported yet."
            ),
        },
        {
            "key": "backup_recovery",
            "weight": 10,
            "passed": bool(
                server_view["mail"]["backup_ready"] or capabilities.get("backup_tools")
            ),
            "detail": (
                "Backup tooling/readiness detected."
                if server_view["mail"]["backup_ready"]
                or capabilities.get("backup_tools")
                else "No host backup tooling or workload backup readiness has been reported."
            ),
        },
    ]
    score = sum(item["weight"] for item in checks if item["passed"])
    status = "ready" if score >= 90 else "attention" if score >= 70 else "not_ready"
    return {
        "server_id": str(server.id),
        "score": score,
        "status": status,
        "checks": checks,
        "network": network,
        "security": {
            "score": latest_security.score if latest_security else None,
            "posture": latest_security.posture if latest_security else "unknown",
            "fingerprint_sha256": latest_security.fingerprint_sha256
            if latest_security
            else None,
            "checked_at": latest_security.created_at.isoformat()
            if latest_security and latest_security.created_at
            else None,
        },
        "engine_contributions": routing_status(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def registration(payload):
    return dict(
        name=payload.name.strip(),
        hostname=_hostname(payload.hostname),
        public_ip=payload.public_ip.strip() if payload.public_ip else None,
        region=payload.region.strip().lower(),
        provider=payload.provider.strip() if payload.provider else None,
        roles_json=json.dumps(_roles(payload.roles), separators=(",", ":")),
        notes=payload.notes.strip() if payload.notes else None,
    )


def apply_update(server, payload):
    changes = payload.model_dump(exclude_unset=True)
    if "roles" in changes:
        server.roles_json = json.dumps(
            _roles(changes.pop("roles")), separators=(",", ":")
        )
    for key, value in changes.items():
        if key in {"name", "region", "provider", "public_ip", "notes"} and isinstance(
            value, str
        ):
            value = value.strip()
        setattr(server, key, value)
