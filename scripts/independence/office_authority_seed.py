"""Optional private Office rehearsal with an independent host relationship projection."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text

from ithute_office.cloud.recovery import SealedLibraryV1, frozen_library
from .mailbox_projection import checked_directory
from .office_hosted_seed import (
    HostedOwnerV1 as HostedOwnerV1,
    _review,
    stage_hosted as stage_hosted,
)
from .office_seed import stage
from .mailbox_authority import (
    AuthorityV1 as AuthorityV1,
    CreatorV2 as CreatorV2,
    SplitAuthorityV2 as SplitAuthorityV2,
    verify_projection as _verify_projection,
)
from .source_contract import require_current_target


@contextmanager
def _approved_bindings(
    db,
    source,
    seal,
    records,
    before,
    after,
    authority,
    captured,
    apply,
    *,
    rotation=False,
):
    require_current_target(db)
    if (
        type(records) is not tuple
        or not records
        or type(apply) is not bool
        or not db.in_transaction()
        or not db.engine.hide_parameters
        or db.dialect.name != "postgresql"
        or not source.hide_parameters
        or authority.dialect.name != "postgresql"
        or not authority.hide_parameters
    ):
        raise ValueError("Expected private Office approval inputs")
    for record in records:
        if type(record) not in (AuthorityV1, SplitAuthorityV2):
            raise ValueError("Expected Office authority v1 or split v2")
        record.validate(captured)
    approved = tuple(record.owner for record in records)
    reviewed, bindings = _review(seal, approved)
    starts = {record.owner.scope(): record.mailbox_created for record in records}
    with authority.connect() as proof, proof.begin():
        _verify_projection(proof, records)
        # Both passes verify the same independently retained seal. A replacement
        # of even one version between passes must fail before decryption.
        with frozen_library(source, seal=seal) as (library_name, rows):
            previous = {}
            for row in rows:
                key = row.owner, row.document
                if not previous.get(key, starts[row.owner]) <= row.created <= captured:
                    raise ValueError("Office version outside approved lifetime")
                previous[key] = row.created
        # Keep the three ownership snapshots open through both staging and
        # rotation. Each operation verifies the source seal on its second read.
        with checked_directory(before, reviewed) as origin, checked_directory(
            after, reviewed
        ) as target:
            current = text("SELECT current_database()")
            names = {origin, target, db.scalar(current)}
            if len(names) != 3:
                raise ValueError("Use distinct frozen databases")
            if rotation and len(names | {library_name, proof.scalar(current)}) != 5:
                raise ValueError("Expected five distinct Office snapshots")
            yield bindings


def stage_authorized(
    db,
    source,
    seal,
    records,
    before,
    after,
    decrypt,
    *,
    authority,
    captured,
    apply=False,
):
    """Verify all dependencies before decoding any title or payload. Never commit."""
    if not callable(decrypt):
        raise ValueError("Expected a private decoder")
    with _approved_bindings(
        db, source, seal, records, before, after, authority, captured, apply
    ) as bindings:
        return stage(db, source, seal, bindings, decrypt, apply=apply)


@dataclass(frozen=True, repr=False)
class HostedRotationV1:
    """Keep privately with both reviews. This cannot authenticate the approver."""

    original: SealedLibraryV1
    replacement: SealedLibraryV1
    records: tuple[AuthorityV1 | SplitAuthorityV2, ...]
    captured: datetime


@dataclass(frozen=True, repr=False)
class HostedResult:
    source: int
    matched: int
    inserted: int
    candidate: HostedRotationV1 | None


def rotate_authorized(
    db,
    source,
    seal,
    records,
    before,
    after,
    old,
    new,
    *,
    authority,
    captured,
    apply=False,
    replay=None,
):
    """Rehearse an unchanged hosted owner under a new key in a separate store."""
    from .office_rotation import rehearse

    with _approved_bindings(
        db,
        source,
        seal,
        records,
        before,
        after,
        authority,
        captured,
        apply,
        rotation=True,
    ) as bindings:
        replacement = None
        if replay is not None:
            if (
                type(replay) is not HostedRotationV1
                or type(replay.replacement) is not SealedLibraryV1
                or replay.original != seal
                or replay.records != records
                or replay.captured != captured
            ):
                raise ValueError("Different hosted rotation approval")
            replacement = replay.replacement

        result = rehearse(
            db, source, seal, bindings, old, new, apply=apply, replay=replacement
        )
        candidate = None
        if result.candidate is not None:
            candidate = HostedRotationV1(seal, result.candidate, records, captured)
        return HostedResult(result.source, result.matched, result.inserted, candidate)
