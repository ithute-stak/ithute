"""Read-only access reconciliation for an offline Accounting restore."""

from dataclasses import dataclass
import re

from ..access.membership import Scope
from .database import connect, revisions, verify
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


def require_owner_visibility(db, relation):
    if relation not in ("memberships", "companies", "journals", "journal_lines", "accounts"):
        raise ValueError("Unexpected Accounting relation")
    # A maintenance login is useful only if this is the original, unfiltered
    # table. An empty result under a restrictive policy is not an inventory.
    visible = db.execute(
        """
        SELECT c.relkind='r' AND NOT c.relispartition AND NOT c.relhasrules
           AND c.relrowsecurity AND c.relforcerowsecurity
           AND pg_get_userbyid(c.relowner) = current_user
           AND current_setting('transaction_read_only') = 'on'
           AND current_setting('transaction_isolation') = 'repeatable read'
           AND NOT EXISTS (SELECT FROM pg_inherits
                           WHERE inhparent=c.oid OR inhrelid=c.oid)
           AND EXISTS (
               SELECT FROM pg_policy p WHERE p.polrelid=c.oid
               AND p.polname='maintenance' AND p.polpermissive AND p.polcmd='*'
               AND p.polroles=ARRAY[c.relowner]
               AND pg_get_expr(p.polqual, p.polrelid)='true'
           )
           AND NOT EXISTS (
               SELECT FROM pg_policy p WHERE p.polrelid=c.oid
               AND NOT p.polpermissive AND p.polcmd IN ('r','*')
           ) AS complete
        FROM pg_class c WHERE c.oid=%s::regclass
    """,
        ("accounting." + relation,),
    ).fetchone()
    if not visible or visible["complete"] is not True:
        raise ValueError("Incomplete Accounting inventory visibility")


def _compare_active(db, approved):
    require_owner_visibility(db, "memberships")
    # Reject extra subjects even if they belong to an entirely unlisted company.
    pending = dict(approved)
    for row in db.execute(
        """SELECT company_id, subject, role FROM accounting.memberships
           WHERE active LIMIT %s""",
        (len(pending) + 1,),
    ):
        grant = pending.pop((row["company_id"], row["subject"]), None)
        if grant is None or grant.grant.role != row["role"]:
            raise ValueError("Unexpected active Accounting grant")
    if pending:
        raise ValueError("Missing active Accounting grant")
    return {"active": len(approved)}


def verify_grant_inventory(maintenance_url, approved):
    """Compare the entire frozen restore with a separately approved active set.

    Offline only. Use the existing unprivileged database owner in a read-only
    snapshot. Run verify_grants separately with the restricted runtime login.
    """
    if type(approved) is not GrantReviewV1:
        raise ValueError("Reviewed Accounting grants required")
    _, current = approved.index()
    with connect(maintenance_url, maintenance=True, read_snapshot=True) as db:
        if verify(db) != len(revisions()):
            raise ValueError("Accounting migrations required")
        return _compare_active(db, current)
