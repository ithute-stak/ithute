"""Read-only access reconciliation for an offline Accounting restore."""

from dataclasses import dataclass
import re

from ..access.membership import Scope
from .database import connect
from .repository import authorize


@dataclass(frozen=True, repr=False)
class GrantReviewV1:
    """All known active grants at capture and at the approved recovery point."""

    captured: tuple[Scope, ...]
    current: tuple[Scope, ...]

    def index(self):
        if not self.captured and not self.current:
            raise ValueError("No Accounting grants to verify")
        result = []
        for items in (self.captured, self.current):
            if type(items) is not tuple:
                raise ValueError("Immutable grant approvals required")
            scopes = {}
            for scope in items:
                if type(scope) is not Scope:
                    raise ValueError("Expected Accounting scope")
                # Validate again even for programmatically copied models.
                checked = Scope.model_validate(scope.model_dump())
                if (
                    not checked.company.id.int
                    or not re.fullmatch(r"[A-Za-z0-9_.@-]{1,128}", checked.subject)
                    or checked != scope
                ):
                    raise ValueError("Invalid Accounting grant")
                key = (checked.company.id, checked.subject)
                if key in scopes:
                    raise ValueError("Duplicate Accounting grant")
                scopes[key] = checked
            result.append(scopes)
        return result


def verify_grants(url, approved):
    """Check the union under runtime row security, without provisioning or repair."""
    if type(approved) is not GrantReviewV1:
        raise ValueError("Reviewed Accounting grants required")
    captured, current = approved.index()
    with connect(url, read_snapshot=True) as db:
        for key in sorted(captured.keys() | current.keys()):
            scope = current.get(key) or captured[key]
            allowed = authorize(db, scope)
            # For a revoked grant, testing only its previous role could miss
            # a different active role restored for the very same subject.
            rows = db.execute(
                """SELECT role FROM accounting.memberships
                   WHERE company_id=%s AND subject=%s AND active""",
                key,
            ).fetchall()
            required = [{"role": scope.grant.role}] if key in current else []
            if allowed != (key in current) or rows != required:
                raise ValueError("Restored Accounting access requires review")
    return dict(active=len(current), revoked=len(captured.keys() - current.keys()))
