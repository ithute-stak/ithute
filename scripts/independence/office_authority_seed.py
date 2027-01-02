"""Optional private Office rehearsal with an independent host relationship projection."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime

from ithute_office.cloud.recovery import SealedLibraryV1
from .office_hosted_seed import (
    HostedOwnerV1 as HostedOwnerV1,
    _review,
    _stable_evidence,
    stage_hosted as stage_hosted,
)
from .office_seed import stage
from .mailbox_authority import (
    AuthorityV1 as AuthorityV1,
    CreatorV2 as CreatorV2,
    CreationV3 as CreationV3,
    SplitAuthorityV2 as SplitAuthorityV2,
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
        if type(record) not in (AuthorityV1, SplitAuthorityV2, CreationV3):
            raise ValueError("Expected a reviewed Office creator record")
        record.validate(captured)
    approved = tuple(record.owner for record in records)
    reviewed, bindings = _review(seal, approved)
    with _stable_evidence(
        db,
        source,
        seal,
        reviewed,
        before,
        after,
        authority=authority,
        records=records,
        captured=captured,
    ):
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
    records: tuple[AuthorityV1 | SplitAuthorityV2 | CreationV3, ...]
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
