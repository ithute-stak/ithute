"""Version identifiers for safe, mailbox-scoped draft replacement."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class DraftVersion:
    uidvalidity: int
    uid: int

    def __post_init__(self):
        for value in (self.uidvalidity, self.uid):
            if type(value) is not int or not 1 <= value <= 4294967295:
                raise ValueError("Invalid IMAP draft version")

    @classmethod
    def from_appenduid(cls, response: bytes) -> "DraftVersion":
        match = re.fullmatch(
            rb"(?:APPENDUID )?([0-9]{1,10}) ([0-9]{1,10})", response.strip()
        )
        if not match:
            raise ValueError("Invalid single-message APPENDUID response")
        return cls(int(match.group(1)), int(match.group(2)))

    def require_uidvalidity(self, current: int) -> None:
        if current != self.uidvalidity:
            raise ValueError("Draft mailbox version changed")


def require_uidplus(client) -> None:
    if b"UIDPLUS" not in {
        str(c).upper().encode() if isinstance(c, str) else c.upper()
        for c in client.capabilities
    }:
        # imaplib caches the pre-login greeting. Some servers advertise
        # UIDPLUS only after authentication. Still require a positive reply.
        capability = getattr(client, "capability", None)
        status, rows = capability() if callable(capability) else ("NO", [])
        if status != "OK" or not any(
            isinstance(row, bytes) and b"UIDPLUS" in row.upper().split()
            for row in rows or []
        ):
            raise ValueError("Draft replacement requires UIDPLUS")


def verify_replacement_target(client, version: DraftVersion) -> None:
    require_uidplus(client)
    _, values = client.response("UIDVALIDITY")
    if not values or not isinstance(values[0], bytes) or not values[0].isdigit():
        raise ValueError("Draft mailbox version unavailable")
    version.require_uidvalidity(int(values[0]))
    verify_active_draft(client, version)


def verify_active_draft(client, version: DraftVersion) -> None:
    status, rows = client.uid("fetch", str(version.uid), "(UID FLAGS)")
    if status != "OK" or not any(
        isinstance(row, bytes)
        and re.search(rb"\bUID " + str(version.uid).encode() + rb"\b", row)
        and re.search(rb"FLAGS \([^)]*\\Draft(?:\s|\))", row, re.I)
        and not re.search(rb"FLAGS \([^)]*\\Deleted(?:\s|\))", row, re.I)
        for row in rows or []
    ):
        raise ValueError("Draft replacement target unavailable")


def retire_replaced_draft(
    client, previous: DraftVersion, replacement: DraftVersion
) -> bool:
    """Never expunge unrelated messages; preserve the new draft on cleanup failure."""
    if (
        previous.uidvalidity != replacement.uidvalidity
        or previous.uid == replacement.uid
    ):
        return False
    return retire_verified_draft(client, previous)


def retire_verified_draft(client, previous: DraftVersion) -> bool:
    verify_replacement_target(client, previous)
    status, _ = client.uid("store", str(previous.uid), "+FLAGS.SILENT", r"(\Deleted)")
    if status != "OK":
        return False
    status, _ = client.uid("expunge", str(previous.uid))
    return status == "OK"
