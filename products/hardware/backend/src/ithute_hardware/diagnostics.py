from typing import Any
from fastapi import HTTPException
from .hardware_prediction import MetricPoint, derive_rate_features


def active_risk(health, predictive_state):
    return health.get("status") == "critical" or predictive_state == "high"


def _hardware_incident_summary(server, health: dict[str, Any], prediction: dict[str, Any]) -> tuple[str, str, str]:
    predictive_state = str(prediction.get("state") or "learning").strip().lower()
    risk_score = prediction.get("risk_score")
    critical = health.get("status") == "critical"
    severity = "critical" if critical else "high"
    if critical:
        title = f"Critical hardware health on {server.name}"
        evidence = list(health.get("evidence") or [])
    else:
        title = f"High predicted hardware failure risk on {server.name}"
        evidence = list(prediction.get("evidence") or [])
    risk_text = f" Predictive risk is {risk_score}/100 ({predictive_state})." if risk_score is not None else ""
    evidence_text = f" Evidence: {'; '.join(str(item) for item in evidence[:5])}." if evidence else ""
    return severity, title, f"{title}.{risk_text}{evidence_text}"


def _number(container: dict[str, Any], key: str) -> float | None:
    raw = container.get(key)
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    value = float(raw)
    if value != value or value in {float("inf"), float("-inf")}:
        return None
    return value


def _validate_payload(payload: dict[str, Any]) -> None:
    if payload.get("schema_version") != 1:
        raise HTTPException(status_code=422, detail="Unsupported hardware telemetry schema version")

    memory = payload.get("memory") if isinstance(payload.get("memory"), dict) else {}
    total = _number(memory, "total_kb")
    available = _number(memory, "available_kb")
    if total is None or total <= 0 or available is None or available < 0 or available > total:
        raise HTTPException(status_code=422, detail="Invalid memory telemetry")

    thermal = payload.get("thermal") if isinstance(payload.get("thermal"), dict) else {}
    zones = _number(thermal, "zones_seen")
    temp = _number(thermal, "max_celsius")
    if zones is None or zones < 0 or zones > 4096:
        raise HTTPException(status_code=422, detail="Invalid thermal telemetry")
    if zones > 0 and (temp is None or temp < -100 or temp > 250):
        raise HTTPException(status_code=422, detail="Invalid thermal temperature")

    pressure = payload.get("pressure") if isinstance(payload.get("pressure"), dict) else {}
    for key in ("cpu_avg10", "memory_avg10", "io_avg10"):
        value = _number(pressure, key)
        if value is not None and value != -1 and not 0 <= value <= 100:
            raise HTTPException(status_code=422, detail=f"Invalid {key}")

    filesystem = payload.get("filesystem") if isinstance(payload.get("filesystem"), dict) else {}
    fs_total = _number(filesystem, "root_total_bytes")
    fs_available = _number(filesystem, "root_available_bytes")
    if fs_total is not None and fs_available is not None:
        if fs_total < 0 or fs_available < 0 or fs_available > fs_total:
            raise HTTPException(status_code=422, detail="Invalid filesystem telemetry")

    devices = payload.get("storage_devices")
    if devices is not None and (not isinstance(devices, list) or len(devices) > 64):
        raise HTTPException(status_code=422, detail="Invalid storage telemetry")


def _prediction_point_from_health(
    health: dict[str, Any],
    previous_payload: dict[str, Any] | None = None,
    current_payload: dict[str, Any] | None = None,
) -> MetricPoint:
    rate = derive_rate_features(previous_payload, current_payload)
    return MetricPoint(
        temperature_celsius=health.get("temperature_celsius"),
        memory_pressure_avg10=health.get("memory_pressure_avg10"),
        io_pressure_avg10=health.get("io_pressure_avg10"),
        filesystem_used_percent=health.get("filesystem_used_percent"),
        cpu_iowait_percent=rate.get("cpu_iowait_percent"),
        cpu_steal_percent=rate.get("cpu_steal_percent"),
        block_io_ms_per_op=rate.get("block_io_ms_per_op"),
        block_weighted_ms_per_op=rate.get("block_weighted_ms_per_op"),
        media_error_delta=rate.get("media_error_delta"),
        network_error_delta=rate.get("network_error_delta"),
        tcp_retrans_delta=rate.get("tcp_retrans_delta"),
        ebpf_inflight_delta=rate.get("ebpf_inflight_delta"),
        ebpf_oom_delta=rate.get("ebpf_oom_delta"),
        ebpf_block_p50_ms=rate.get("ebpf_block_p50_ms"),
        ebpf_block_p95_ms=rate.get("ebpf_block_p95_ms"),
        ebpf_block_p99_ms=rate.get("ebpf_block_p99_ms"),
        ecc_corrected_delta=rate.get("ecc_corrected_delta"),
        ecc_uncorrected_delta=rate.get("ecc_uncorrected_delta"),
    )


def _health(payload: dict[str, Any]) -> dict[str, Any]:
    score = 100
    evidence: list[str] = []
    critical = False

    thermal = payload.get("thermal") if isinstance(payload.get("thermal"), dict) else {}
    temperature = _number(thermal, "max_celsius")
    if temperature is not None and (_number(thermal, "zones_seen") or 0) > 0:
        if temperature >= 85:
            score -= 35
            critical = True
            evidence.append(f"host temperature {temperature:.1f}C")
        elif temperature >= 75:
            score -= 20
            evidence.append(f"host temperature {temperature:.1f}C")
        elif temperature >= 65:
            score -= 8
            evidence.append(f"host temperature {temperature:.1f}C")

    pressure = payload.get("pressure") if isinstance(payload.get("pressure"), dict) else {}
    memory_pressure = _number(pressure, "memory_avg10")
    io_pressure = _number(pressure, "io_avg10")
    for label, value in (("memory pressure", memory_pressure), ("I/O pressure", io_pressure)):
        if value is None or value < 0:
            continue
        if value >= 30:
            score -= 25
            evidence.append(f"{label} avg10 {value:.1f}%")
        elif value >= 15:
            score -= 12
            evidence.append(f"{label} avg10 {value:.1f}%")
        elif value >= 5:
            score -= 5
            evidence.append(f"{label} avg10 {value:.1f}%")

    filesystem = payload.get("filesystem") if isinstance(payload.get("filesystem"), dict) else {}
    fs_total = _number(filesystem, "root_total_bytes")
    fs_available = _number(filesystem, "root_available_bytes")
    fs_used_percent = None
    if fs_total and fs_total > 0 and fs_available is not None:
        fs_used_percent = max(0.0, min(100.0, ((fs_total - fs_available) / fs_total) * 100))
        if fs_used_percent >= 97:
            score -= 30
            critical = True
            evidence.append(f"root filesystem {fs_used_percent:.1f}% used")
        elif fs_used_percent >= 90:
            score -= 15
            evidence.append(f"root filesystem {fs_used_percent:.1f}% used")
        elif fs_used_percent >= 80:
            score -= 6
            evidence.append(f"root filesystem {fs_used_percent:.1f}% used")

    reliability = payload.get("memory_reliability") if isinstance(payload.get("memory_reliability"), dict) else {}
    ecc_corrected = _number(reliability, "corrected_errors") or 0
    ecc_uncorrected = _number(reliability, "uncorrected_errors") or 0
    if ecc_uncorrected > 0:
        score -= 45
        critical = True
        evidence.append(f"ECC uncorrected memory errors={int(ecc_uncorrected)}")
    elif ecc_corrected > 0:
        score -= min(20, 4 + int(min(ecc_corrected, 16)))
        evidence.append(f"ECC corrected memory errors={int(ecc_corrected)}")

    bmc = payload.get("bmc") if isinstance(payload.get("bmc"), dict) else {}
    bmc_critical = int(_number(bmc, "critical_count") or 0)
    bmc_warning = int(_number(bmc, "warning_count") or 0)
    if bmc_critical > 0:
        score -= min(40, 20 + bmc_critical * 5)
        critical = True
        evidence.append(f"BMC reports {bmc_critical} critical sensor condition(s)")
    elif bmc_warning > 0:
        score -= min(15, bmc_warning * 3)
        evidence.append(f"BMC reports {bmc_warning} warning sensor condition(s)")

    storage_warnings = 0
    devices = payload.get("storage_devices") if isinstance(payload.get("storage_devices"), list) else []
    for item in devices[:64]:
        if not isinstance(item, dict):
            continue
        failed = item.get("health_passed") is False
        critical_warning = _number(item, "critical_warning") or 0
        media_errors = _number(item, "media_errors") or 0
        percentage_used = _number(item, "percentage_used")
        device_temp = _number(item, "temperature_celsius")

        if failed or critical_warning > 0:
            storage_warnings += 1
            score -= 35
            critical = True
            evidence.append(f"{item.get('device') or 'storage'} reports critical SMART/NVMe health")
        elif media_errors > 0:
            storage_warnings += 1
            score -= 18
            evidence.append(f"{item.get('device') or 'storage'} media errors={int(media_errors)}")
        if percentage_used is not None and percentage_used >= 95:
            storage_warnings += 1
            score -= 15
            evidence.append(f"{item.get('device') or 'storage'} {percentage_used:.0f}% endurance used")
        if device_temp is not None and device_temp >= 75:
            storage_warnings += 1
            score -= 10
            evidence.append(f"{item.get('device') or 'storage'} temperature {device_temp:.1f}C")

    score = max(0, min(100, score))
    status = "critical" if critical or score < 50 else "warning" if score < 80 else "healthy"
    return {
        "score": score,
        "status": status,
        "evidence": evidence[:20],
        "temperature_celsius": temperature,
        "memory_pressure_avg10": memory_pressure,
        "io_pressure_avg10": io_pressure,
        "filesystem_used_percent": fs_used_percent,
        "storage_warning_count": storage_warnings,
        "ecc_corrected_errors": int(ecc_corrected),
        "ecc_uncorrected_errors": int(ecc_uncorrected),
        "bmc_critical_count": bmc_critical,
        "bmc_warning_count": bmc_warning,
    }
