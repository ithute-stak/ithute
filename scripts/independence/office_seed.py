"""Explicit v1 rehearsal for a frozen, independently approved Office-only extract."""

from itertools import zip_longest
import json

from sqlalchemy import func, select, text

from ithute_office.cloud.models import Snapshot
from ithute_office.cloud.recovery import (
    LibraryV1,
    SealedLibraryV1,
    checked_versions,
    frozen_library,
)
from .source_contract import require_current_target


def _validate(row, address, decrypt):
    # The target codec must already be able to reopen this approved ciphertext.
    # Never return plaintext or include a decoding error in a report.
    try:
        payload = decrypt(row.payload)
        if type(payload) is not str or len(payload.encode()) > 1_500_000:
            raise ValueError
        pages = json.loads(payload)
        if (
            json.dumps(
                pages,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
            != payload
        ):
            raise ValueError
        Snapshot(
            address=address,
            scope=row.owner,
            document=row.document,
            kind=row.kind,
            previous=row.revision - 1,
            title=decrypt(row.title),
            pages=pages,
        )
    except Exception:
        raise ValueError("Office revision requires independent review") from None


def reviewed_owners(approved, bindings):
    if type(bindings) is not tuple:
        raise ValueError("Expected reviewed Office owners")
    count = approved.expected()
    # Each tuple is a separately attested source scope, target scope and
    # private address. There is no inference from a matching address.
    owners = {}
    for binding in bindings:
        if (
            type(binding) is not tuple
            or len(binding) != 3
            or any(type(value) is not str or not value.strip() for value in binding)
            or binding[0] != binding[1]
            or binding[0] in owners
        ):
            raise ValueError("Missing or ambiguous Office mapping")
        owners[binding[0]] = binding[2]
    if len(owners) != count or set(owners) != {head[0] for head in approved.heads}:
        raise ValueError("Unexpected Office ownership")
    return owners


def stage(db, source, approved, bindings, decrypt, *, apply=False):
    """Insert a complete library or verify exact replay. Caller owns the transaction."""
    require_current_target(db)
    seal = approved if type(approved) is SealedLibraryV1 else None
    if seal is not None:
        seal.validate()
        approved = seal.library
    if (
        not db.in_transaction()
        or db.dialect.name != "postgresql"
        or not db.engine.hide_parameters
        or not source.hide_parameters
        or type(approved) is not LibraryV1
        or type(apply) is not bool
        or type(bindings) is not tuple
        or not callable(decrypt)
    ):
        raise ValueError("Expected transaction and reviewed v1 inputs")
    owners = reviewed_owners(approved, bindings)
    with frozen_library(source, seal=seal) as (origin, rows), db.begin_nested():
        if db.scalar(text("SELECT current_database()")) == origin:
            raise ValueError("Use a separately named target")
        previous = db.scalar(text("SHOW lock_timeout"))
        db.execute(text("SET LOCAL lock_timeout = '5s'"))
        if apply:
            db.execute(
                text(
                    "LOCK TABLE ONLY public.imail_office_versions IN SHARE ROW EXCLUSIVE MODE"
                )
            )
        else:
            db.execute(
                text(
                    "LOCK TABLE ONLY public.imail_office_versions IN ACCESS SHARE MODE"
                )
            )
        table = checked_versions(db)
        total = select(func.count()).select_from(table)
        existing = db.scalar(total)
        seen = 0
        for key, row in zip_longest(approved.retained(), rows):
            if (
                key is None
                or row is None
                or tuple(row[:4]) != key
                or row.created is None
            ):
                raise ValueError("Incomplete or unexpected Office history")
            _validate(row, owners[row.owner], decrypt)
            values = dict(row._mapping)
            if apply and not existing:
                db.execute(table.insert().values(**values))
            if existing or apply:
                match = (
                    db.execute(
                        select(table).where(
                            table.c.owner == row.owner,
                            table.c.document == row.document,
                            table.c.revision == row.revision,
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                if match is None or dict(match) != values:
                    raise ValueError("Conflicting Office revision")
            seen += 1
        if db.scalar(total) != (seen if existing or apply else 0):
            raise ValueError("Unreconciled Office rows")
        db.execute(
            text("SELECT set_config('lock_timeout', :old, true)"), dict(old=previous)
        )
    return dict(
        source=seen, matched=existing, inserted=seen if apply and not existing else 0
    )
