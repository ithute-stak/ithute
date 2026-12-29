import json
from datetime import datetime, timezone
from pathlib import Path

from app.services.operations_product import (
    evaluate_backup, _parse_time, drill_history,
)
from app.core.config import settings


class BackupStatusError(RuntimeError):
    pass


def _root() -> Path:
    return Path(settings.backup_status_dir)


def _read_json(path: Path) -> dict | None:
    try:
        if not path.is_file():
            return None
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def backup_operational_status() -> dict:
    root = _root()
    last_run = _read_json(root / "last-run.json")
    health = _read_json(root / "health.json")
    offsite = _read_json(root / "offsite.json")
    now = datetime.now(timezone.utc)
    return evaluate_backup(last_run, health, offsite, settings, now)


def restore_drill_history(limit: int = 20) -> list[dict]:
    path = _root() / "restore-drills.jsonl"
    if not path.is_file():
        return []
    try:
        return drill_history(path.read_text(encoding="utf-8").splitlines(), limit)
    except OSError as exc:
        raise BackupStatusError("Unable to read restore-drill history") from exc
