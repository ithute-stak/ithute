def _state(value: float | None) -> str:
    if value is None:
        return "unknown"
    return "ok" if value >= 1 else "down"


def service_health(_query) -> dict:
    backend = _query('up{job="mailbox-dns-backend"}')
    smtp = _query('probe_success{job="smtp-synthetic"}')
    imap = _query('probe_success{job="imap-synthetic"}')
    dns = _query('probe_success{job="dns-synthetic"}')
    queue_total = _query("mailbox_dns_mail_queue_total")
    backup_success = _query("mailbox_dns_backup_last_run_success")
    return {
        "status": "ok"
        if all(
            v is not None and v >= 1 for v in (backend, smtp, imap, dns, backup_success)
        )
        else "degraded",
        "services": {
            "backend": _state(backend),
            "smtp": _state(smtp),
            "imap": _state(imap),
            "authoritative_dns": _state(dns),
            "backup": _state(backup_success),
        },
        "mail_queue_total": int(queue_total) if queue_total is not None else None,
    }


def service_level(_query, target) -> dict:
    availability = _query("mailbox_dns:slo_availability_7d")
    error_budget_remaining = _query("mailbox_dns:slo_error_budget_remaining_7d")
    burn_rate_1h = _query("mailbox_dns:slo_burn_rate_1h")
    return {
        "window": "7d",
        "target": target,
        "availability": availability,
        "error_budget_fraction": 1.0 - target,
        "error_budget_remaining": error_budget_remaining,
        "burn_rate_1h": burn_rate_1h,
        "status": "unknown"
        if availability is None
        else ("meeting" if availability >= target else "breached"),
    }


def product_report(product, heartbeat):
    status = product.operational_status.value
    if heartbeat is not None:
        status = heartbeat.status.value
    return {
        "id": product.id,
        "name": product.name,
        "category": product.category,
        "version": (
            heartbeat.version if heartbeat and heartbeat.version else product.version
        ),
        "status": status,
        "maintenance_mode": product.maintenance_mode,
        "public_url": product.public_url,
        "api_url": product.api_url,
        "health_url": product.health_url,
        "deployment_target": product.deployment_target,
        "database": {
            "ownership": product.database_ownership,
            "engine": product.database_engine,
            "status": heartbeat.database_status if heartbeat else "unknown",
        },
        "services": {
            "auth": heartbeat.auth_status if heartbeat else "configured",
            "push": heartbeat.push_status if heartbeat else "configured",
            "realtime": heartbeat.realtime_status if heartbeat else "configured",
            "event_bus": product.event_bus_mode,
        },
        "containers": heartbeat.container_summary_json if heartbeat else {},
        "metrics": heartbeat.metrics_json if heartbeat else {},
        "last_error": heartbeat.last_error if heartbeat else None,
        "last_seen_at": heartbeat.observed_at.isoformat() if heartbeat else None,
        "metadata": product.metadata_json or {},
    }
