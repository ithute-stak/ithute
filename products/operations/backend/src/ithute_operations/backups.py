from datetime import datetime
import json


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def evaluate_backup(last_run, health, offsite, settings, now):
    reasons: list[str] = []

    if health is None:
        reasons.append("backup health metadata is unavailable")
    elif not health.get("healthy", False):
        reasons.append("latest restore point is stale or repository health failed")

    if last_run is None:
        reasons.append("scheduled backup run metadata is unavailable")
    elif last_run.get("status") != "success":
        reasons.append("most recent scheduled backup failed")

    last_success = _parse_time((last_run or {}).get("finished_at"))
    age_seconds = None
    if last_success:
        age_seconds = max(0, int((now - last_success).total_seconds()))
        if age_seconds > settings.backup_max_age_seconds:
            reasons.append(
                "latest successful backup is older than the allowed recovery-point window"
            )
    elif last_run is not None:
        reasons.append("latest successful backup timestamp is invalid")

    offsite_age_seconds = None
    if offsite is not None:
        offsite_checked = _parse_time(offsite.get("checked_at"))
        if offsite_checked:
            offsite_age_seconds = max(0, int((now - offsite_checked).total_seconds()))
        if settings.backup_require_offsite:
            if not offsite.get("healthy", False):
                reasons.append("required off-site backup verification failed")
            elif (
                offsite_age_seconds is None
                or offsite_age_seconds > settings.backup_offsite_max_age_seconds
            ):
                reasons.append("required off-site backup verification is stale")
    elif settings.backup_require_offsite:
        reasons.append("required off-site backup metadata is unavailable")

    healthy = not reasons
    severity = "ok" if healthy else "critical"
    return {
        "healthy": healthy,
        "severity": severity,
        "reasons": reasons,
        "operator_action": None
        if healthy
        else "Inspect backup-scheduler logs, repository access, and run the documented restore drill before clearing the alert.",
        "last_run": last_run,
        "repository_health": health,
        "offsite": offsite,
        "offsite_required": settings.backup_require_offsite,
        "offsite_age_seconds": offsite_age_seconds,
        "offsite_max_age_seconds": settings.backup_offsite_max_age_seconds,
        "last_success_age_seconds": age_seconds,
        "max_age_seconds": settings.backup_max_age_seconds,
        "checked_at": now.isoformat(),
    }


def drill_history(lines, limit):
    rows = []
    for line in lines:
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            rows.append(value)
    return rows[-limit:][::-1]
