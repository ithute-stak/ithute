"""Offline key change rehearsal on reviewed Office snapshots. Never run at startup."""

from dataclasses import dataclass
from itertools import zip_longest
from types import SimpleNamespace

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import func, select, text

from ithute_office.cloud.recovery import (
    SealedLibraryV1,
    checked_versions,
    frozen_library,
    history_digest,
    version_rows,
)
from .office_seed import _validate, reviewed_owners
from .source_contract import require_current_target


@dataclass(frozen=True, repr=False)
class RotationV1:
    source: int
    matched: int
    inserted: int
    candidate: SealedLibraryV1 | None


def _read(codec, value):
    try:
        return codec.decrypt(value.encode("ascii")).decode("utf-8")
    except Exception:
        raise ValueError("Office key or ciphertext mismatch") from None


def _separate(codec, value):
    try:
        codec.decrypt(value.encode("ascii"))
    except InvalidToken:
        return
    except Exception:
        raise ValueError("Invalid Office ciphertext") from None
    raise ValueError("Independent Office keys required")


def _check_pair(old, new, original, replacement):
    for field in ("title", "payload"):
        before, after = getattr(original, field), getattr(replacement, field)
        if before == after or _read(old, before) != _read(new, after):
            raise ValueError("Re-encrypted revision differs")
        _separate(old, after)
        _separate(new, before)


def rehearse(db, source, approved, bindings, old, new, *, apply=False, replay=None):
    """Caller owns the transaction. Recheck an existing copy only with its retained seal."""
    require_current_target(db)
    if (
        type(approved) is not SealedLibraryV1
        or type(old) is not Fernet
        or type(new) is not Fernet
        or not db.engine.hide_parameters
        or not source.hide_parameters
        or type(apply) is not bool
    ):
        raise ValueError("Reviewed sealed extract and private Office codecs required")
    approved.validate()
    owners = reviewed_owners(approved.library, bindings)
    if replay is not None:
        if type(replay) is not SealedLibraryV1 or replay.library != approved.library:
            raise ValueError("Inconsistent Office replay manifest")
        replay.validate()
    with frozen_library(source, seal=approved) as (origin, rows), db.begin_nested():
        if db.scalar(text("SELECT current_database()")) == origin:
            raise ValueError("Distinct snapshots required")
        previous = db.scalar(text("SHOW lock_timeout"))
        db.execute(text("SET LOCAL lock_timeout='5s'"))
        db.execute(
            text(
                "LOCK TABLE ONLY public.imail_office_versions IN SHARE ROW EXCLUSIVE MODE"
            )
        )
        table = checked_versions(db)
        total = select(func.count()).select_from(table)
        existing = db.scalar(total)
        if bool(existing) != (replay is not None):
            raise ValueError(
                "Rotation requires an empty target or a sealed existing copy"
            )
        if replay is not None:
            with version_rows(db, table) as evidence:
                if history_digest(replay.library, evidence) != replay.digest:
                    raise ValueError("Office replay does not match retained approval")
        seen = 0
        for key, row in zip_longest(approved.library.retained(), rows):
            if key is None or row is None or tuple(row[:4]) != key:
                raise ValueError("Unexpected Office history")
            _validate(row, owners[row.owner], lambda token: _read(old, token))
            # Keep only one revision in memory. No plaintext enters a SQL parameter.
            if not existing:
                values = dict(row._mapping)
                for field in ("title", "payload"):
                    token = values[field]
                    _separate(new, token)
                    values[field] = new.encrypt(
                        _read(old, token).encode("utf-8")
                    ).decode("ascii")
                if apply:
                    db.execute(table.insert().values(**values))
                else:
                    _check_pair(old, new, row, SimpleNamespace(**values))
            if existing or apply:
                match = db.execute(
                    select(
                        table.c.owner,
                        table.c.document,
                        table.c.revision,
                        table.c.kind,
                        table.c.created,
                        table.c.title,
                        table.c.payload,
                    ).where(
                        table.c.owner == row.owner,
                        table.c.document == row.document,
                        table.c.revision == row.revision,
                    )
                ).one_or_none()
                if match is None or tuple(match[:5]) != tuple(row[:5]):
                    raise ValueError("Rotated version or owner mismatch")
                _check_pair(old, new, row, match)
                _validate(match, owners[row.owner], lambda token: _read(new, token))
            seen += 1
        if db.scalar(total) != (seen if existing or apply else 0):
            raise ValueError("Unreconciled rotation")
        candidate = None
        if existing or apply:
            with version_rows(db, table) as final:
                candidate = SealedLibraryV1(
                    approved.library, history_digest(approved.library, final)
                )
            if existing and candidate != replay:
                raise ValueError("Office replay changed")
        db.execute(
            text("SELECT set_config('lock_timeout',:prior,true)"), dict(prior=previous)
        )
    return RotationV1(seen, existing, seen if apply and not existing else 0, candidate)
