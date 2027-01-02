import json
import urllib.error
import urllib.parse
import urllib.request

from app.services.operations_product import (
    service_health, service_level, _state,
)
from app.core.config import settings


class OperationsStatusError(RuntimeError):
    pass


def _query(expression: str) -> float | None:
    params = urllib.parse.urlencode({"query": expression})
    request = urllib.request.Request(f"{settings.prometheus_url.rstrip('/')}/api/v1/query?{params}")
    try:
        with urllib.request.urlopen(request, timeout=settings.prometheus_timeout_seconds) as response:
            payload = json.loads(response.read())
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise OperationsStatusError("Prometheus operations telemetry is unavailable") from exc

    if payload.get("status") != "success":
        raise OperationsStatusError("Prometheus query failed")
    result = payload.get("data", {}).get("result", [])
    if not result:
        return None
    try:
        return float(result[0]["value"][1])
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise OperationsStatusError("Prometheus returned an invalid query result") from exc


def operations_status() -> dict:
    return service_health(_query)


def slo_status() -> dict:
    return service_level(_query, settings.operations_slo_target)
