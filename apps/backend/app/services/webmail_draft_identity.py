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
        match = re.fullmatch(rb"(?:APPENDUID )?([0-9]{1,10}) ([0-9]{1,10})", response.strip())
        if not match:
            raise ValueError("Invalid single-message APPENDUID response")
        return cls(int(match.group(1)), int(match.group(2)))

    def require_uidvalidity(self, current: int) -> None:
        if current != self.uidvalidity:
            raise ValueError("Draft mailbox version changed")
