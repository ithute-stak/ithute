"""Private chart evidence for offline Accounting recovery. No account rows are returned."""

from dataclasses import dataclass
from hashlib import sha256
import json
import re
from uuid import UUID

from ..companies.model import Company
from .database import connect, revisions, verify
from .models import ChartEntry
from .recovery import require_owner_visibility


@dataclass(frozen=True, repr=False)
class ChartReviewV1:
    company: Company
    count: int
    digest: str


def chart_index(approved):
    if type(approved) is not tuple or not approved:
        raise ValueError("Expected immutable chart evidence")
    result = {}
    for item in approved:
        if (
            type(item) is not ChartReviewV1
            or type(item.company) is not Company
            or Company.model_validate(item.company.model_dump()) != item.company
            or not item.company.id.int
            or item.company.id in result
            or type(item.count) is not int
            or item.count < 0
            or type(item.digest) is not str
            or not re.fullmatch("[a-f0-9]{64}", item.digest)
        ):
            raise ValueError("Invalid or duplicate chart evidence")
        result[item.company.id] = item
    return result


def _measure(company, rows):
    """Require increasing immutable IDs and a forest of same-kind parents."""
    digest = sha256(b"ithute.accounting.chart.v1\0" + company.id.bytes)
    parents = {}
    codes = set()
    previous = 0
    for row in rows:
        entry = ChartEntry.model_validate(row, strict=True)
        if (
            entry.company_id != company.id
            or entry.id.int <= previous
            or entry.code in codes
            or not entry.name.strip()
        ):
            raise ValueError("Ambiguous account or company")
        previous = entry.id.int
        parents[entry.id] = (entry.parent_id, entry.kind)
        codes.add(entry.code)
        payload = json.dumps(
            entry.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
        ).encode()
        digest.update(len(payload).to_bytes(8, "big"))
        digest.update(payload)

    complete: set[UUID] = set()
    for key, (_, kind) in parents.items():
        path = set()
        while key is not None:
            if key not in parents or parents[key][1] != kind or key in path:
                raise ValueError("Invalid chart ancestry")
            if key in complete:
                break
            path.add(key)
            key = parents[key][0]
        complete.update(path)
    return ChartReviewV1(company, len(parents), digest.hexdigest())


def inventory(db, company):
    if db.execute(
        """
        SELECT 1 FROM accounting.journal_lines l WHERE l.company_id=%s
            AND NOT EXISTS (SELECT FROM accounting.accounts a
                WHERE a.company_id=l.company_id AND a.id=l.account_id)
        LIMIT 1
    """,
        (company.id,),
    ).fetchone():
        raise ValueError("Journal line without a visible account")
    with db.cursor(name="accounting_chart_review") as cursor:
        cursor.itersize = 256
        cursor.execute(
            """
            SELECT company_id, id, code, name, kind, parent_id
            FROM accounting.accounts WHERE company_id=%s ORDER BY id
        """,
            (company.id,),
        )
        return _measure(company, cursor)


def review_charts(maintenance_url):
    """Measure all companies, even those with no active reader, in a single snapshot."""
    with connect(maintenance_url, maintenance=True, read_snapshot=True) as db:
        if verify(db) != len(revisions()):
            raise ValueError("Accounting migrations required")
        for relation in ("companies", "accounts", "journal_lines"):
            require_owner_visibility(db, relation)
        if db.execute("""
            SELECT 1 FROM (
                SELECT company_id FROM accounting.accounts
                UNION ALL SELECT company_id FROM accounting.journal_lines
            ) item WHERE NOT EXISTS (
                SELECT FROM accounting.companies c WHERE c.company_id=item.company_id
            ) LIMIT 1
        """).fetchone():
            raise ValueError("Chart outside company inventory")
        companies = db.execute("""
            SELECT company_id AS id,slug,name,currency,timezone
            FROM accounting.companies ORDER BY company_id
        """).fetchall()
        result = tuple(inventory(db, Company(**row)) for row in companies)
        chart_index(result)
        return result


def verify_charts(maintenance_url, approved):
    expected = chart_index(approved)
    if chart_index(review_charts(maintenance_url)) != expected:
        raise ValueError("Restored chart inventory differs")
    return dict(companies=len(expected), accounts=sum(item.count for item in approved))
