"""Resolve exactly one identifier type without matching nullable columns."""
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import User
from .security import normalize_email, normalize_phone


def lookup_user(db: Session, identifier: str, *, active_only: bool = True) -> User | None:
    raw = identifier.strip()
    if "@" in raw:
        match = User.email == normalize_email(raw)
    elif re.fullmatch(r"\+?[0-9() .-]+", raw):
        phone = normalize_phone(raw)
        if not phone:
            return None
        match = User.phone == phone
    else:
        return None
    query = select(User).where(match)
    if active_only:
        query = query.where(User.is_active.is_(True))
    return db.scalar(query)
