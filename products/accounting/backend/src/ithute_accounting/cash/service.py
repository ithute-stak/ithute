from datetime import date
from typing import Literal
from uuid import UUID

from ..persistence.models import Dates
from .models import Movement


class Cash:
    def __init__(self, conn, company_id):
        self._conn = conn
        self._id = company_id

    def register(self, account_id: UUID, kind: Literal["bank", "cash", "petty_cash"]):
        self._conn.execute(
            """INSERT INTO accounting.cashbooks(company_id,account_id,kind)
            VALUES (%s,%s,%s)""",
            (self._id, account_id, kind),
        )

    def request(self, movement: Movement) -> UUID:
        """Returns a pending journal for independent approval, never a payment instruction."""
        return self._conn.execute(
            "SELECT accounting.request_cash(%s,%s::jsonb) AS id",
            (self._id, movement.model_dump_json()),
        ).fetchone()["id"]

    def balances(self, through: date):
        rows = self._conn.execute(
            """
            SELECT b.account_id,a.name,a.code,b.kind,c.currency,
              coalesce(sum(l.debit_minor-l.credit_minor) FILTER (WHERE j.status='posted' AND j.posted_on<=%s),0) AS balance_minor
            FROM accounting.cashbooks b JOIN accounting.companies c USING(company_id)
            JOIN accounting.accounts a ON a.company_id=b.company_id AND a.id=b.account_id
            LEFT JOIN accounting.journal_lines l ON l.company_id=b.company_id AND l.account_id=b.account_id
            LEFT JOIN accounting.journals j ON j.company_id=l.company_id AND j.id=l.journal_id
            WHERE b.company_id=%s GROUP BY b.account_id,a.name,a.code,b.kind,c.currency ORDER BY a.code
            """,
            (through, self._id),
        ).fetchall()
        for row in rows:
            row["balance_minor"] = int(row["balance_minor"])
        return rows

    def cashbook(self, account_id: UUID, dates: Dates):
        rows = self._conn.execute(
            """
            WITH activity AS (
                SELECT j.id AS journal_id,l.position,j.reference,j.description,j.posted_on,j.decided_at,
                    l.debit_minor,l.credit_minor,coalesce(cmd.request->>'kind',j.kind) AS kind,
                    sum(l.debit_minor-l.credit_minor) OVER (
                        ORDER BY j.posted_on,j.decided_at,j.id,l.position ROWS UNBOUNDED PRECEDING
                    ) AS balance_minor
                FROM accounting.cashbooks b JOIN accounting.journal_lines l USING(company_id,account_id)
                JOIN accounting.journals j ON j.company_id=l.company_id AND j.id=l.journal_id
                LEFT JOIN accounting.cash_commands cmd ON cmd.company_id=j.company_id AND cmd.journal_id=j.id
                WHERE b.company_id=%s AND b.account_id=%s AND j.status='posted' AND j.posted_on<=%s
            ) SELECT * FROM activity WHERE posted_on>=%s ORDER BY posted_on,decided_at,journal_id,position
            """,
            (self._id, account_id, dates.ends, dates.starts),
        ).fetchall()
        for row in rows:
            row["balance_minor"] = int(row["balance_minor"])
        return rows

    def flow(self, dates: Dates):
        """Consolidate by journal before separating receipts and payments."""
        row = self._conn.execute(
            """
            WITH net AS (
                SELECT j.id,j.posted_on,j.kind,sum(l.debit_minor-l.credit_minor) AS amount
                FROM accounting.cashbooks b JOIN accounting.journal_lines l USING(company_id,account_id)
                JOIN accounting.journals j ON j.company_id=l.company_id AND j.id=l.journal_id
                WHERE b.company_id=%s AND j.status='posted' AND j.posted_on<=%s
                GROUP BY j.id,j.posted_on,j.kind
            )
            SELECT sum(amount) FILTER (WHERE posted_on<%s OR kind='opening') AS opening_minor,
              sum(amount) FILTER (WHERE posted_on>=%s AND amount>0 AND kind<>'opening') AS inflow_minor,
              -sum(amount) FILTER (WHERE posted_on>=%s AND amount<0 AND kind<>'opening') AS outflow_minor,
              sum(amount) AS closing_minor FROM net
        """,
            (self._id, dates.ends, dates.starts, dates.starts, dates.starts),
        ).fetchone()
        return {k: int(v or 0) for k, v in row.items()}
