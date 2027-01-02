from __future__ import annotations

import fcntl
import os
import tempfile
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Domain, MailNode
from app.models.domains import DomainStatus
from app.models.mail import DistributionGroup, MailAlias, Mailbox, MailboxStatus
from app.services.mail_operations_product import MailRoutingSyncError, _safe_host, route_tables


def _routing_dir() -> Path | None:
    raw = (settings.mail_routing_dir or "").strip()
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        raise MailRoutingSyncError("MAIL_ROUTING_DIR must be an absolute path")
    return path


def _atomic_write(path: Path, payload: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o640)
        os.replace(temporary, path)
        directory_fd = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _lines(mapping: dict[str, str]) -> str:
    if not mapping:
        return ""
    return "".join(f"{key} {mapping[key]}\n" for key in sorted(mapping))


def build_mail_routing(db: Session) -> dict[str, dict[str, str]]:
    domains = db.scalars(
        select(Domain).where(Domain.status == DomainStatus.verified, Domain.mail_enabled.is_(True))
    ).all()
    return route_tables(
        domains, db.scalars(select(MailNode)).all(),
        db.scalars(select(Mailbox).where(Mailbox.status == MailboxStatus.active)).all(),
        lambda: db.scalars(select(MailAlias).where(MailAlias.active.is_(True))).all(),
        lambda: db.scalars(select(DistributionGroup).where(DistributionGroup.active.is_(True))).all(),
        settings.mail_node_stale_seconds, settings.mail_gateway_internal_host,
    )


def sync_mail_routing(db: Session) -> dict[str, int]:
    root = _routing_dir()
    routes = build_mail_routing(db)
    counts = {key: len(value) for key, value in routes.items()}
    if root is None:
        return counts

    root.mkdir(parents=True, exist_ok=True)
    lock_path = root / ".routing.lock"
    with lock_path.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        _atomic_write(root / "relay-domains.cf", _lines(routes["relay_domains"]))
        _atomic_write(root / "relay-recipients.cf", _lines(routes["relay_recipients"]))
        _atomic_write(root / "transport.cf", _lines(routes["transport"]))
        _atomic_write(root / "virtual-aliases.cf", _lines(routes["virtual_aliases"]))
        _atomic_write(root / ".ready", "ready\n")
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    return counts
