from __future__ import annotations

import json
import math
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

from app.services.operations_product import (
    _pct, _rounded, _container_key, _runtime_alert, runtime_report,
)
from app.core.config import settings


class InfrastructureTelemetryError(RuntimeError):
    pass


def _prometheus(expression: str) -> list[dict[str, Any]]:
    params = urllib.parse.urlencode({"query": expression})
    request = urllib.request.Request(f"{settings.prometheus_url.rstrip('/')}/api/v1/query?{params}")
    try:
        with urllib.request.urlopen(request, timeout=settings.prometheus_timeout_seconds) as response:
            payload = json.loads(response.read())
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise InfrastructureTelemetryError("Live infrastructure telemetry is unavailable") from exc

    if payload.get("status") != "success":
        raise InfrastructureTelemetryError("Prometheus infrastructure query failed")
    result = payload.get("data", {}).get("result", [])
    return result if isinstance(result, list) else []


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _scalar(expression: str) -> float | None:
    rows = _prometheus(expression)
    if not rows:
        return None
    try:
        return _number(rows[0]["value"][1])
    except (KeyError, IndexError, TypeError):
        return None


def _first_scalar(*expressions: str) -> float | None:
    for expression in expressions:
        value = _scalar(expression)
        if value is not None:
            return value
    return None


def _vector(expression: str) -> list[tuple[dict[str, str], float]]:
    output: list[tuple[dict[str, str], float]] = []
    for row in _prometheus(expression):
        try:
            labels = row.get("metric") or {}
            value = _number(row["value"][1])
        except (KeyError, IndexError, TypeError):
            continue
        if not isinstance(labels, dict) or value is None:
            continue
        output.append(({str(key): str(item) for key, item in labels.items()}, value))
    return output


def _container_map(expression: str) -> dict[str, tuple[dict[str, str], float]]:
    rows: dict[str, tuple[dict[str, str], float]] = {}
    for labels, value in _vector(expression):
        name = _container_key(labels)
        if not name:
            continue
        previous = rows.get(name)
        if previous is None or value > previous[1]:
            rows[name] = (labels, value)
    return rows


def live_infrastructure_telemetry() -> dict[str, Any]:
    return runtime_report(_scalar, _first_scalar, _container_map)
