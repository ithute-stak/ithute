"""Offline v1 hosted-mailbox evidence for sealed, unchanged-scope Office imports."""

from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID

from sqlalchemy import text

from ithute_office.cloud.recovery import SealedLibraryV1
from .office_seed import stage
from .source_contract import require_current_target
from .mailbox_projection import checked_directory as _checked_directory


@dataclass(frozen=True, repr=False)
class HostedOwnerV1:
    """Reviewed separately from the version history and both mailbox extracts."""

    mailbox: UUID
    tenant: UUID
    domain: UUID
    creator: UUID
    address: str

    def scope(self):
        if any(
            type(key) is not UUID or not key.int
            for key in (self.mailbox, self.tenant, self.domain, self.creator)
        ):
            raise ValueError("Missing Office mailbox identity")
        value = self.address
        if (
            type(value) is not str
            or not value.isascii()
            or not value.isprintable()
            or value != value.lower()
            or " " in value
            or len(value) > 320
            or value.count("@") != 1
        ):
            raise ValueError("Expected a canonical hosted address")
        local, domain = value.split("@")
        if not 1 <= len(local) <= 64 or not domain:
            raise ValueError("Invalid hosted address")
        # Matches MailboxRepository.office_owner with standalone.runtime.digest.
        return sha256(("office:hosted:" + str(self.mailbox)).encode()).hexdigest()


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
