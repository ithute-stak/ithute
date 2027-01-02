def _limits(plan) -> dict:
    return {
        "mailboxes": plan.included_mailboxes,
        "domains": plan.included_domains,
        "storage_bytes": plan.included_storage_mb * 1024 * 1024,
        "api_keys": plan.max_api_keys,
        "hosted_projects": plan.included_hosted_projects,
        "hosting_storage_bytes": plan.hosting_storage_mb * 1024 * 1024,
        "hosting_memory_mb_per_project": plan.hosting_memory_mb_per_project,
        "hosting_cpu_millicores_per_project": plan.hosting_cpu_millicores_per_project,
        "hosting_pids_per_project": plan.hosting_pids_per_project,
        "hosting_database_count": plan.hosting_database_limit,
        "hosting_database_storage_bytes": plan.hosting_database_storage_mb
        * 1024
        * 1024,
        "hosting_source_storage_bytes": plan.hosting_source_storage_mb * 1024 * 1024,
    }


_GIB = 1024 * 1024 * 1024


def _overage_rates(plan) -> dict[str, int]:
    return {
        "mailboxes": int(plan.overage_mailbox_minor or 0),
        "domains": int(plan.overage_domain_minor or 0),
        "storage_gb": int(plan.overage_storage_gb_minor or 0),
        "api_keys": int(plan.overage_api_key_minor or 0),
        "hosted_projects": int(plan.overage_hosted_project_minor or 0),
        "hosting_storage_gb": int(plan.overage_hosting_storage_gb_minor or 0),
        "hosting_database_count": int(plan.overage_database_minor or 0),
        "hosting_database_storage_gb": int(plan.overage_database_storage_gb_minor or 0),
        "hosting_source_storage_gb": int(plan.overage_source_storage_gb_minor or 0),
    }


def _billable_units(used: int, included: int, *, bytes_to_gb: bool = False) -> int:
    extra = max(0, int(used) - int(included))
    if not bytes_to_gb:
        return extra
    return (extra + _GIB - 1) // _GIB if extra else 0


def calculate_overage(plan, usage: dict) -> dict:
    limits = _limits(plan)
    rates = _overage_rates(plan)
    specs = (
        (
            "mailboxes",
            usage["mailboxes"],
            limits["mailboxes"],
            rates["mailboxes"],
            False,
        ),
        ("domains", usage["domains"], limits["domains"], rates["domains"], False),
        (
            "storage_gb",
            usage["allocated_storage_bytes"],
            limits["storage_bytes"],
            rates["storage_gb"],
            True,
        ),
        ("api_keys", usage["api_keys"], limits["api_keys"], rates["api_keys"], False),
        (
            "hosted_projects",
            usage["hosted_projects"],
            limits["hosted_projects"],
            rates["hosted_projects"],
            False,
        ),
        (
            "hosting_storage_gb",
            usage["hosting_storage_bytes"],
            limits["hosting_storage_bytes"],
            rates["hosting_storage_gb"],
            True,
        ),
        (
            "hosting_database_count",
            usage["hosting_database_count"],
            limits["hosting_database_count"],
            rates["hosting_database_count"],
            False,
        ),
        (
            "hosting_database_storage_gb",
            usage["hosting_database_storage_bytes"],
            limits["hosting_database_storage_bytes"],
            rates["hosting_database_storage_gb"],
            True,
        ),
        (
            "hosting_source_storage_gb",
            usage["hosting_source_storage_bytes"],
            limits["hosting_source_storage_bytes"],
            rates["hosting_source_storage_gb"],
            True,
        ),
    )
    items = []
    unpriced_metrics = []
    total_minor = 0
    for metric, used, included, rate_minor, bytes_to_gb in specs:
        units = _billable_units(used, included, bytes_to_gb=bytes_to_gb)
        amount_minor = units * rate_minor if plan.allow_metered_overages else 0
        if units:
            items.append(
                {
                    "metric": metric,
                    "units": units,
                    "rate_minor": rate_minor,
                    "amount_minor": amount_minor,
                }
            )
            if plan.allow_metered_overages and rate_minor <= 0:
                unpriced_metrics.append(metric)
            total_minor += amount_minor
    return {
        "enabled": bool(plan.allow_metered_overages),
        "fully_priced": bool(plan.allow_metered_overages) and not unpriced_metrics,
        "currency": plan.currency,
        "estimated_minor": total_minor,
        "items": items,
        "unpriced_metrics": unpriced_metrics,
        "rates": rates,
    }


def _can_meter_resource(
    plan, resource: str, usage: dict, limits: dict, requested_storage_bytes: int
) -> bool:
    if not plan.allow_metered_overages:
        return False
    rates = _overage_rates(plan)
    if resource == "domain":
        return rates["domains"] > 0
    if resource == "api_key":
        return rates["api_keys"] > 0
    if resource == "storage":
        return rates["storage_gb"] > 0
    if resource == "hosting_storage":
        return rates["hosting_storage_gb"] > 0
    if resource == "hosting_database_storage":
        return rates["hosting_database_storage_gb"] > 0
    if resource == "hosting_source_storage":
        return rates["hosting_source_storage_gb"] > 0
    if resource == "mailbox":
        count_over = usage["mailboxes"] + 1 > limits["mailboxes"]
        storage_over = (
            usage["allocated_storage_bytes"] + requested_storage_bytes
            > limits["storage_bytes"]
        )
        return (not count_over or rates["mailboxes"] > 0) and (
            not storage_over or rates["storage_gb"] > 0
        )
    if resource == "hosting_project":
        count_over = usage["hosted_projects"] + 1 > limits["hosted_projects"]
        storage_over = (
            usage["hosting_storage_bytes"] + requested_storage_bytes
            > limits["hosting_storage_bytes"]
        )
        return (not count_over or rates["hosted_projects"] > 0) and (
            not storage_over or rates["hosting_storage_gb"] > 0
        )
    if resource == "hosting_database":
        count_over = (
            usage["hosting_database_count"] + 1 > limits["hosting_database_count"]
        )
        storage_over = (
            usage["hosting_database_storage_bytes"] + requested_storage_bytes
            > limits["hosting_database_storage_bytes"]
        )
        return (not count_over or rates["hosting_database_count"] > 0) and (
            not storage_over or rates["hosting_database_storage_gb"] > 0
        )
    return False
