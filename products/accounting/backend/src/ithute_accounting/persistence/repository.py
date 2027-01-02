from contextlib import contextmanager
from uuid import UUID

from ..access.membership import Directory, Scope
from ..banking.reconciliation import Banking
from ..cash.service import Cash
from ..companies.model import Company
from ..inventory.service import Inventory
from ..ledger.engine import Ledger
from ..payables.reports import Payables
from ..purchases.service import Purchases
from ..receivables.reports import Receivables
from ..sales.service import Sales
from .database import connect
from .models import Account, ChartEntry, Dates, FiscalYear, Period


def authorize(conn, scope: Scope):
    cid = scope.company.id
    conn.execute(
        """SELECT set_config('accounting.company',%s,true),
                    set_config('accounting.subject',%s,true)""",
        (str(cid), scope.subject),
    )
    row = conn.execute(
        """SELECT c.company_id AS id,c.slug,c.name,c.currency,c.timezone
        FROM accounting.companies c JOIN accounting.memberships m USING(company_id)
        WHERE c.company_id=%s AND m.subject=%s AND m.active AND m.role=%s""",
        (cid, scope.subject, scope.grant.role),
    ).fetchone()
    return row is not None and Company(**row) == scope.company


class DatabaseDirectory:
    def __init__(self, url, credentials: Directory):
        self.url = url
        self.credentials = credentials

    def for_subject(self,subject,tenant):
        return self._checked(self.credentials.for_subject(subject,tenant))

    def resolve(self, token):
        return self._checked(self.credentials.resolve(token))

    def _checked(self,scopes):
        if not scopes:
            return scopes
        with connect(self.url) as conn:
            return tuple(s for s in scopes if authorize(conn, s))


@contextmanager
def transaction(url, scope: Scope):
    """Accept only scopes resolved from trusted credentials at the application boundary."""
    with connect(url) as conn:
        if not authorize(conn, scope):
            raise PermissionError("Company unavailable")
        yield Books(conn, scope)


class Books:
    def __init__(self, conn, scope):
        self._conn = conn
        self._id = scope.company.id
        self.ledger = Ledger(conn, scope)
        self.banking = Banking(conn, self._id)
        self.cash = Cash(conn, self._id)
        self.inventory = Inventory(conn, self._id)
        self.purchases = Purchases(conn, self._id)
        self.payables = Payables(conn, self._id)
        self.sales = Sales(conn, self._id)
        self.receivables = Receivables(conn, self._id)

    def accounts(self) -> list[ChartEntry]:
        return [
            ChartEntry(**r)
            for r in self._conn.execute(
                "SELECT * FROM accounting.accounts WHERE company_id=%s ORDER BY code",
                (self._id,),
            )
        ]

    def add_account(self, account: Account) -> ChartEntry:
        row = self._conn.execute(
            """INSERT INTO accounting.accounts(company_id, code, name, kind, parent_id)
           VALUES (%s,%s,%s,%s,%s) RETURNING *""",
            (self._id, account.code, account.name, account.kind, account.parent_id),
        ).fetchone()
        return ChartEntry(**row)

    def add_year(self, dates: Dates) -> FiscalYear:
        return FiscalYear(
            **self._conn.execute(
                """INSERT INTO accounting.fiscal_years(company_id,starts,ends)
            VALUES (%s,%s,%s) RETURNING *""",
                (self._id, dates.starts, dates.ends),
            ).fetchone()
        )

    def add_period(self, year_id: UUID, dates: Dates) -> Period:
        row = self._conn.execute(
            """INSERT INTO accounting.periods(company_id,year_id,year_starts,year_ends,starts,ends)
            SELECT company_id,id,starts,ends,%s,%s FROM accounting.fiscal_years
            WHERE company_id=%s AND id=%s RETURNING company_id,id,year_id,starts,ends,closed""",
            (dates.starts, dates.ends, self._id, year_id),
        ).fetchone()
        if not row:
            raise LookupError("Unknown fiscal year")
        return Period(**row)

    def close_period(self, period_id: UUID) -> Period:
        row = self._conn.execute(
            """UPDATE accounting.periods SET closed=true WHERE company_id=%s
            AND id=%s AND NOT closed RETURNING company_id,id,year_id,starts,ends,closed""",
            (self._id, period_id),
        ).fetchone()
        if not row:
            raise LookupError("Open period unavailable")
        return Period(**row)

    def periods(self) -> list[Period]:
        return [
            Period(**r)
            for r in self._conn.execute(
                """SELECT company_id,id,year_id,starts,ends,closed FROM accounting.periods
            WHERE company_id=%s ORDER BY starts""",
                (self._id,),
            )
        ]

    def years(self) -> list[FiscalYear]:
        return [
            FiscalYear(**r)
            for r in self._conn.execute(
                "SELECT * FROM accounting.fiscal_years WHERE company_id=%s ORDER BY starts",
                (self._id,),
            )
        ]

    def audit(self, after: int = 0):
        return self._conn.execute(
            """SELECT * FROM accounting.audit
            WHERE company_id=%s AND seq>%s ORDER BY seq LIMIT 100""",
            (self._id, after),
        ).fetchall()
