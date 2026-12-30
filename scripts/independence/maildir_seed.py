"""Explicit rehearsal on frozen, dedicated hosted mailbox projections only."""

from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

from ithute_imail.standalone.maildir_recovery import MaildirV1, OwnerV1, rehearse
from .mailbox_projection import checked_directory


@dataclass(frozen=True, repr=False)
class ApprovalV1:
    tenant: UUID
    domain: UUID
    creator: UUID
    mailbox: UUID
    address: str
    capture: UUID

    def check(self, manifest):
        owner = OwnerV1(self.tenant, self.domain, self.creator, self.mailbox)
        owner.identity()
        if (
            type(manifest) is not MaildirV1
            or type(self.capture) is not UUID
            or self.capture != manifest.capture
            or manifest.owner != owner
            or type(self.address) is not str
            or not self.address.isascii()
            or not self.address.isprintable()
            or self.address.lower() != self.address
            or self.address.count("@") != 1
            or " " in self.address
            or len(self.address) > 320
        ):
            raise ValueError("Unreviewed Maildir mapping")
        local, domain = self.address.split("@")
        if not 1 <= len(local) <= 64 or not domain:
            raise ValueError("Expected canonical mailbox address")
        return owner


@contextmanager
def rehearsal(manifest, approval, before, after):
    """Require the same approved owner in two distinct stores before reading the archive."""
    if type(approval) is not ApprovalV1:
        raise ValueError("Expected separate Maildir ownership approval")
    owner = approval.check(manifest)
    reviewed = {owner.mailbox: approval}
    with rehearse(manifest) as trial:

        def stage(codec, entries, *, apply=False):
            with checked_directory(before, reviewed) as origin, checked_directory(
                after, reviewed
            ) as target:
                if origin == target:
                    raise ValueError("Separate mailbox snapshots required")
                return trial.stage(owner, codec, entries, apply=apply)

        yield trial.home, stage
