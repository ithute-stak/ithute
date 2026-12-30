"""Offline v1 hosted-mailbox evidence for sealed, unchanged-scope Office imports."""

from sqlalchemy import text

from ithute_office.cloud.recovery import SealedLibraryV1
from .office_seed import stage
from .source_contract import require_current_target
from .mailbox_authority import HostedOwnerV1 as HostedOwnerV1
from .mailbox_projection import checked_directory as _checked_directory


def _review(seal, approved):
    if type(seal) is not SealedLibraryV1 or type(approved) is not tuple:
        raise ValueError("Sealed history and separate mailbox approvals required")
    seal.validate()
    expected = {owner for owner, *_ in seal.library.heads}
    if len(approved) != len(expected):
        raise ValueError("Incomplete mailbox approvals")
    by_id, addresses, domains, names = {}, set(), {}, {}
    bindings = []
    for item in approved:
        if type(item) is not HostedOwnerV1:
            raise ValueError("Expected hosted mailbox evidence")
        scope = item.scope()
        name = item.address.split("@")[1]
        if (
            scope not in expected
            or item.mailbox in by_id
            or item.address in addresses
            or domains.setdefault(item.domain, (item.tenant, name))
            != (item.tenant, name)
            or names.setdefault(name, item.domain) != item.domain
        ):
            raise ValueError("Ambiguous Office mailbox ownership")
        expected.remove(scope)
        addresses.add(item.address)
        by_id[item.mailbox] = item
        bindings.append((scope, scope, item.address))
    return by_id, tuple(bindings)


def stage_hosted(db, source, seal, approved, before, after, decrypt, *, apply=False):
    """Require both frozen mailbox projections before even a preview or replay."""
    require_current_target(db)
    reviewed, bindings = _review(seal, approved)
    if (
        not db.in_transaction()
        or db.dialect.name != "postgresql"
        or not db.engine.hide_parameters
        or not source.hide_parameters
        or type(apply) is not bool
        or not callable(decrypt)
    ):
        raise ValueError("Caller-owned Office transaction required")
    with _checked_directory(before, reviewed) as origin, _checked_directory(
        after, reviewed
    ) as target:
        if len({origin, target, db.scalar(text("SELECT current_database()"))}) != 3:
            raise ValueError("Use distinct frozen databases")
        return stage(db, source, seal, bindings, decrypt, apply=apply)
