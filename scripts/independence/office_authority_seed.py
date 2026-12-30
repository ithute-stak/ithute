"""Optional private Office rehearsal with an independent host relationship projection."""

from ithute_office.cloud.recovery import frozen_library
from .office_hosted_seed import HostedOwnerV1 as HostedOwnerV1, _review, stage_hosted
from .mailbox_authority import (
    AuthorityV1 as AuthorityV1,
    CreatorV2 as CreatorV2,
    SplitAuthorityV2 as SplitAuthorityV2,
    verify_projection as _verify_projection,
)
from .source_contract import require_current_target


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
    _review(seal, approved)
    starts = {record.owner.scope(): record.mailbox_created for record in records}
    with authority.connect() as proof, proof.begin():
        _verify_projection(proof, records)
        # Both passes verify the same independently retained seal. A replacement
        # of even one version between passes must fail before decryption.
        with frozen_library(source, seal=seal) as (_, rows):
            previous = {}
            for row in rows:
                key = row.owner, row.document
                if not previous.get(key, starts[row.owner]) <= row.created <= captured:
                    raise ValueError("Office version outside approved lifetime")
                previous[key] = row.created
        return stage_hosted(
            db, source, seal, approved, before, after, decrypt, apply=apply
        )
