"""Explicit offline copy of reviewed product-local inboxes between isolated stores."""

from dataclasses import dataclass
from hashlib import sha256
from itertools import batched
import json
import re

from sqlalchemy import select, text

from ithute_shared.login.notices import notices, preferences
from ithute_shared.login.storage import accounts
from .source_contract import freeze_source, require_current_target
from .target_contract import require_product_store


@dataclass(frozen=True, repr=False)
class InboxReviewV1:
    product: str
    owners: int
    preferences: int
    events: int
    muted: int
    digest: str


@dataclass(frozen=True, repr=False)
class _Inventory:
    database: str
    owners: tuple
    settings: tuple
    events: tuple

    def receipt(self, product):
        digest = sha256(b"ithute.inbox.v1\0")
        for group, rows in (
            ("product", [(product,)]),
            ("owner", self.owners),
            ("preference", self.settings),
            ("event", self.events),
        ):
            for row in rows:
                digest.update(
                    json.dumps([group, *row], separators=(",", ":")).encode() + b"\n"
                )
        return InboxReviewV1(
            product,
            len(self.owners),
            len(self.settings),
            len(self.events),
            sum(not row.visible for row in self.events),
            digest.hexdigest(),
        )


def _valid_text(value, limit):
    return type(value) is str and bool(value.strip()) and len(value) <= limit


def _identifier(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{32}", value)


def _read(db, product, *, writing=False):
    if (
        type(product) is not str
        or not re.fullmatch("[a-z][a-z0-9_]*", product)
        or db.get_execution_options().get("schema_translate_map")
    ):
        raise ValueError("Original product store required")
    require_product_store(db, product, accounts, preferences, notices, apply=writing)
    a = accounts.c
    owners = tuple(
        db.execute(
            select(
                a.id, a.tenant, a.subject, a.active, a.username, a.issuer, a.external_id
            ).order_by(a.id.collate("C"))
        )
    )
    ids = {row.id for row in owners}
    if (
        not owners
        or len(ids) != len(owners)
        or len({(row.tenant, row.subject) for row in owners}) != len(owners)
        or any(
            not _identifier(row.id)
            or type(row.active) is not bool
            or not all(
                isinstance(key, str) and key.strip()
                for key in (row.tenant, row.subject, row.username)
            )
            or (row.issuer is None) != (row.external_id is None)
            for row in owners
        )
    ):
        raise ValueError("Missing or ambiguous owner")
    settings = tuple(
        db.execute(select(preferences).order_by(preferences.c.account.collate("C")))
    )
    if any(row.account not in ids or type(row.enabled) is not bool for row in settings):
        raise ValueError("Invalid inbox preference")
    events = tuple(db.execute(select(notices).order_by(notices.c.id.collate("C"))))
    seen = set()
    for row in events:
        if (
            row.account not in ids
            or not _identifier(row.id)
            or row.id in seen
            or not _valid_text(row.event, 128)
            or type(row.created) is not int
            or row.created < 0
            or type(row.visible) is not bool
            or (
                row.read_at is not None
                and (type(row.read_at) is not int or row.read_at < row.created)
            )
        ):
            raise ValueError("Invalid inbox event")
        if row.visible:
            if not _valid_text(row.title, 180) or not _valid_text(row.body, 4096):
                raise ValueError("Invalid visible notice")
        elif (row.title, row.body, row.read_at) != ("", "", None):
            raise ValueError("Unexpected content on muted event")
        seen.add(row.id)
    return _Inventory(
        db.scalar(text("SELECT current_database()")), owners, settings, events
    )


def _snapshot(engine, product):
    with engine.begin() as db:
        freeze_source(db)
        return _read(db, product)


def review(source, product):
    """Return only counts and private review evidence, never account credentials."""
    return _snapshot(source, product).receipt(product)


def _approved(source, approved):
    if (
        type(approved) is not InboxReviewV1
        or any(
            type(n) is not int or n < 0
            for n in (
                approved.owners,
                approved.preferences,
                approved.events,
                approved.muted,
            )
        )
        or type(approved.digest) is not str
    ):
        raise ValueError("Expected a version 1 inbox review")
    current = _snapshot(source, approved.product)
    if current.receipt(approved.product) != approved:
        raise ValueError("Source differs from approved inbox inventory")
    return current


def _compare(current, candidate):
    if current.database == candidate.database or current.owners != candidate.owners:
        raise ValueError("Separate store with matching owners required")
    return current.settings == candidate.settings and current.events == candidate.events


def reconcile(source, restored, approved):
    """Compare both offline copies with independent approval. Never repair on read."""
    current = _approved(source, approved)
    if not _compare(current, _snapshot(restored, approved.product)):
        raise ValueError("Isolate divergent inbox history")
    return approved.events


def stage(source, target, approved):
    """Insert once into empty tables. Caller owns the outer transaction and rollback."""
    require_current_target(target)
    if not target.engine.hide_parameters:
        raise ValueError("Use a parameter-hiding engine")
    current = _approved(source, approved)
    with target.begin_nested():
        previous = _read(target, approved.product, writing=True)
        if _compare(current, previous):
            return 0
        if previous.settings or previous.events:
            raise ValueError("Refusing partial or conflicting inbox history")
        for table, rows in ((preferences, current.settings), (notices, current.events)):
            # One statement per bounded batch keeps a database rejection inside
            # the savepoint even with pipelined executemany drivers.
            for batch in batched(rows, 250):
                target.execute(
                    table.insert().values([dict(row._mapping) for row in batch])
                )
        if not _compare(current, _read(target, approved.product)):
            raise ValueError("Staged inbox differs from source")
        return len(current.settings) + len(current.events)
