"""All-or-nothing offline iMail recovery for one approved tenant inventory."""

from collections.abc import Iterable
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
from datetime import datetime, timezone
from threading import Lock
from types import MappingProxyType
from uuid import UUID

from sqlalchemy import text

from ithute_imail.standalone.maildir_recovery import MaildirV1, rehearse
from ithute_imail.standalone.runtime import MailboxArchive
from .mailbox_authority import (
    AuthorityV1,
    CreationV3,
    SplitAuthorityV2,
    verify_projection,
)
from .mailbox_projection import checked_directory
from .maildir_seed import ApprovalV1


@dataclass(frozen=True, repr=False)
class ReviewV1:
    tenant: UUID
    captured: datetime
    approvals: tuple[ApprovalV1, ...]
    inventories: tuple[MaildirV1, ...]
    records: tuple[AuthorityV1 | SplitAuthorityV2 | CreationV3, ...]

    def check(self):
        if type(self.tenant) is not UUID or not self.tenant.int:
            raise ValueError("Missing tenant review")
        if any(
            type(items) is not tuple or not items
            for items in (self.approvals, self.inventories, self.records)
        ):
            raise ValueError("Complete independent evidence required")
        owners, names, domains, addresses = {}, {}, {}, set()
        for record in self.records:
            if type(record) not in (AuthorityV1, SplitAuthorityV2, CreationV3):
                raise ValueError("Unreviewed domain or mailbox creator")
            record.validate(self.captured)
            o = record.owner
            name = o.address.split("@")[1]
            if (
                o.tenant != self.tenant
                or o.mailbox in owners
                or o.address in addresses
                or domains.setdefault(o.domain, name) != name
                or names.setdefault(name, o.domain) != o.domain
            ):
                raise ValueError("Ambiguous domain or mailbox scope")
            owners[o.mailbox] = o
            addresses.add(o.address)

        # Compare exact nanoseconds. Mail can predate a local mailbox, but a
        # file newer than this frozen capture requires separate review.
        elapsed = self.captured - datetime(1970, 1, 1, tzinfo=timezone.utc)
        cutoff = (
            (elapsed.days * 86400 + elapsed.seconds) * 1000000 + elapsed.microseconds
        ) * 1000
        inventories = {}
        for manifest in self.inventories:
            if type(manifest) is not MaildirV1:
                raise ValueError("Invalid mailbox inventory")
            manifest.inventory()
            if any(item.modified_ns > cutoff for item in manifest.files):
                raise ValueError("File is newer than the approved capture")
            key = manifest.owner.mailbox
            if key in inventories:
                raise ValueError("Repeated mailbox inventory")
            inventories[key] = manifest
        approved = {}
        for item in self.approvals:
            if type(item) is not ApprovalV1 or type(item.mailbox) is not UUID:
                raise ValueError("Invalid mailbox review")
            key = item.mailbox
            owner = owners.get(key)
            if key in approved or owner is None or key not in inventories:
                raise ValueError("Unmatched mailbox approval")
            item.check(inventories[key])
            if (item.tenant, item.domain, item.creator, item.address) != (
                owner.tenant,
                owner.domain,
                owner.creator,
                owner.address,
            ):
                raise ValueError("Maildir owner differs from verified creator")
            approved[key] = item
        if approved.keys() != owners.keys() or approved.keys() != inventories.keys():
            raise ValueError("Incomplete approved inventory")
        return approved, inventories


@dataclass(frozen=True, repr=False)
class ArchiveV1:
    mailbox: UUID
    codec: MailboxArchive
    entries: Iterable[tuple[str, bytes]]


@contextmanager
def rehearsal(review, before, after, authority):
    """Yield a serialised staging function. Homes expire on context exit."""
    if (
        type(review) is not ReviewV1
        or authority.dialect.name != "postgresql"
        or not authority.hide_parameters
    ):
        raise ValueError("Separate private mailbox authority required")
    approved, inventories = review.check()
    gate = Lock()
    active = True
    published = {}

    def confirm():
        # Use fresh snapshots at both ends. The inputs must still be offline
        # and frozen externally: this cannot detect a change reverted in between.
        with authority.begin() as proof:
            verify_projection(proof, review.records)
            name = proof.scalar(text("SELECT current_database()"))
            with checked_directory(before, approved) as left, checked_directory(
                after, approved
            ) as right:
                if len({name, left, right}) != 3:
                    raise ValueError("Three distinct frozen projections required")
        return name, left, right

    with ExitStack() as lifetime:

        def stage(archives, *, apply=False):
            with gate, ExitStack() as attempt:
                if not active or type(apply) is not bool or type(archives) is not tuple:
                    raise ValueError("Expected an active, explicit rehearsal")
                by_id = {}
                for source in archives:
                    if (
                        type(source) is not ArchiveV1
                        or type(source.mailbox) is not UUID
                        or type(source.codec) is not MailboxArchive
                        or source.mailbox in by_id
                    ):
                        raise ValueError("Invalid or repeated mailbox source")
                    by_id[source.mailbox] = source
                if by_id.keys() != approved.keys():
                    raise ValueError("Incomplete or foreign mailbox sources")
                stores = confirm()
                trials = published or {
                    key: attempt.enter_context(rehearse(manifest))
                    for key, manifest in inventories.items()
                }
                counts = dict(
                    mailboxes=len(trials), messages=0, files=0, inserted=0, matched=0
                )
                for key, trial in trials.items():
                    source = by_id[key]
                    result = trial.stage(
                        inventories[key].owner,
                        source.codec,
                        source.entries,
                        apply=apply,
                    )
                    for name, value in result.items():
                        counts[name] += value
                if apply or published:
                    for trial in trials.values():
                        trial.verify()
                if confirm() != stores:
                    raise ValueError("Mailbox projections changed")
                if apply and not published:
                    lifetime.enter_context(attempt.pop_all())
                    published.update(trials)
                # A preview never returns private paths, even on replay.
                homes = (
                    {key: trial.home for key, trial in published.items()}
                    if apply
                    else {}
                )
                return counts, MappingProxyType(homes)

        try:
            yield stage
        finally:
            with gate:
                active = False
