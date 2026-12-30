"""Offline company journal comparison using only restricted runtime access."""

from dataclasses import dataclass
from hashlib import sha256
import re
from uuid import UUID

from ..access.membership import Scope
from .database import connect
from .repository import authorize


@dataclass(frozen=True, repr=False)
class JournalReviewV1:
    company: UUID
    journals: int
    lines: int
    digest: str

    def validate(self, company):
        if (
            type(self.company) is not UUID
            or not self.company.int
            or self.company != company
            or type(self.journals) is not int
            or self.journals < 0
            or type(self.lines) is not int
            or not 2 * self.journals <= self.lines <= 500 * self.journals
            or type(self.digest) is not str
            or not re.fullmatch("[a-f0-9]{64}", self.digest)
        ):
            raise ValueError("Invalid journal evidence")


def _inventory(db, company):
    # Pin the PostgreSQL rendering used for dates inside jsonb. Compare only
    # like-version stores. No document, account or amount is returned.
    db.execute("SET LOCAL TIME ZONE 'UTC'")
    db.execute("SET LOCAL DateStyle = 'ISO, YMD'")
    if (
        db.execute(
            """
        SELECT 1 FROM accounting.journals j
        LEFT JOIN accounting.journal_lines l
          ON l.company_id=j.company_id AND l.journal_id=j.id
        WHERE j.company_id=%s GROUP BY j.id
        HAVING count(l.position) NOT BETWEEN 2 AND 500
            OR sum(l.debit_minor) <> sum(l.credit_minor)
            OR sum(l.debit_minor) <= 0
        LIMIT 1
    """,
            (company,),
        ).fetchone()
        or db.execute(
            """
        SELECT 1 FROM accounting.journal_lines l
        WHERE l.company_id=%s AND NOT EXISTS (
            SELECT FROM accounting.journals j
            WHERE j.company_id=l.company_id AND j.id=l.journal_id
        ) LIMIT 1
    """,
            (company,),
        ).fetchone()
    ):
        raise ValueError("Incomplete or unbalanced journal history")

    digest = sha256(b"ithute.accounting.journals.v1\0" + company.bytes)

    def measure(marker, query):
        count = 0
        with db.cursor(name="accounting_recovery") as cursor:
            cursor.itersize = 256
            cursor.execute(query, (company,))
            for row in cursor:
                encoded = row["payload"].encode("utf-8")
                digest.update(marker + len(encoded).to_bytes(8, "big"))
                digest.update(encoded)
                count += 1
        return count

    journals = measure(
        b"J",
        """
        SELECT to_jsonb(j)::text AS payload FROM accounting.journals j
        WHERE j.company_id=%s ORDER BY j.id
    """,
    )
    lines = measure(
        b"L",
        """
        SELECT to_jsonb(l)::text AS payload FROM accounting.journal_lines l
        WHERE l.company_id=%s ORDER BY l.journal_id,l.position
    """,
    )
    return JournalReviewV1(company, journals, lines, digest.hexdigest())


def review_journals(runtime_url, scope):
    """Measure one frozen company for separate, private review and retention."""
    if type(scope) is not Scope:
        raise ValueError("Expected Accounting scope")
    checked = Scope.model_validate(scope.model_dump())
    if not checked.company.id.int or checked != scope:
        raise ValueError("Invalid Accounting scope")
    with connect(runtime_url, read_snapshot=True) as db:
        if not authorize(db, checked):
            raise PermissionError("Company unavailable")
        return _inventory(db, checked.company.id)


def verify_journals(runtime_url, scope, approved):
    """Compare to an independently retained inventory, never a new local baseline."""
    if type(approved) is not JournalReviewV1 or type(scope) is not Scope:
        raise ValueError("Expected reviewed journal evidence")
    approved.validate(scope.company.id)
    actual = review_journals(runtime_url, scope)
    if actual != approved:
        raise ValueError("Restored journal history differs")
    return {"journals": actual.journals, "lines": actual.lines}
