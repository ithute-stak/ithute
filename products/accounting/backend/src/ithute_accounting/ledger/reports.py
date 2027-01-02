from datetime import date
from uuid import UUID

from ..persistence.models import Dates


class Reports:
    def __init__(self, conn, company_id):
        self._conn = conn
        self._id = company_id

    def movements(self, account: UUID, dates: Dates):
        """Debit-positive running balance includes history before the requested range."""
        rows = self._conn.execute(
            """
            WITH activity AS (
                SELECT j.id,j.posted_on,j.reference,j.description,j.currency,l.position,
                    l.debit_minor,l.credit_minor,
                    sum(l.debit_minor-l.credit_minor) OVER (
                       ORDER BY j.posted_on,j.decided_at,j.id,l.position ROWS UNBOUNDED PRECEDING
                    ) AS balance_minor, j.decided_at
                FROM accounting.journal_lines l JOIN accounting.journals j
                    ON j.company_id=l.company_id AND j.id=l.journal_id
                WHERE l.company_id=%s AND l.account_id=%s AND j.status='posted' AND j.posted_on<=%s
            ) SELECT * FROM activity WHERE posted_on>=%s ORDER BY posted_on,decided_at,id,position
        """,
            (self._id, account, dates.ends, dates.starts),
        ).fetchall()

        for row in rows:
            row["balance_minor"] = int(row["balance_minor"])
        return rows

    def trial_balance(self, through: date):
        """Cumulative net balances per account. Pending and rejected entries never contribute."""
        rows = self._conn.execute(
            """
            SELECT a.id,a.code,a.name,a.kind,
                sum(l.debit_minor) AS turnover_debit_minor,
                sum(l.credit_minor) AS turnover_credit_minor,
                greatest(sum(l.debit_minor-l.credit_minor),0) AS debit_minor,
                greatest(sum(l.credit_minor-l.debit_minor),0) AS credit_minor
            FROM accounting.journal_lines l JOIN accounting.journals j
                ON j.company_id=l.company_id AND j.id=l.journal_id
            JOIN accounting.accounts a ON a.company_id=l.company_id AND a.id=l.account_id
            WHERE j.company_id=%s AND j.posted_on<=%s AND j.status='posted'
            GROUP BY a.company_id,a.id ORDER BY a.code
        """,
            (self._id, through),
        ).fetchall()
        for row in rows:
            for name in (
                "debit_minor",
                "credit_minor",
                "turnover_debit_minor",
                "turnover_credit_minor",
            ):
                row[name] = int(row[name])
        if sum(row["debit_minor"] - row["credit_minor"] for row in rows):
            raise ArithmeticError("Trial balance out of balance")
        return rows

    def income_statement(self, dates: Dates):
        amounts = {"income": 0, "expense": 0}
        for row in self._conn.execute(
            """
            SELECT a.kind,sum(l.debit_minor-l.credit_minor) AS net
            FROM accounting.journal_lines l JOIN accounting.journals j
                ON j.company_id=l.company_id AND j.id=l.journal_id
            JOIN accounting.accounts a ON a.company_id=l.company_id AND a.id=l.account_id
            WHERE j.company_id=%s AND j.status='posted' AND j.posted_on BETWEEN %s AND %s
            AND a.kind IN ('income','expense') GROUP BY a.kind
        """,
            (self._id, dates.starts, dates.ends),
        ):
            amounts[row["kind"]] = int(row["net"])
        income = -amounts["income"]
        expense = amounts["expense"]
        return {
            "income_minor": income,
            "expenses_minor": expense,
            "profit_minor": income - expense,
        }

    def balance_sheet(self, through: date):
        amounts = dict.fromkeys(
            ("asset", "liability", "equity", "income", "expense"), 0
        )
        for row in self.trial_balance(through):
            amounts[row["kind"]] += int(row["debit_minor"] - row["credit_minor"])
        return {
            "assets_minor": amounts["asset"],
            "liabilities_minor": -amounts["liability"],
            "equity_minor": -amounts["equity"],
            "unclosed_earnings_minor": -amounts["income"] - amounts["expense"],
        }

    def statements(self, dates: Dates, currency: str):
        """Period results and closing balances from a single posted-ledger snapshot."""
        rows = self._conn.execute(
            """
            SELECT a.kind,j.currency,
                   sum(l.debit_minor::numeric - l.credit_minor) AS closing,
                   coalesce(sum(l.debit_minor::numeric - l.credit_minor)
                            FILTER (WHERE j.posted_on >= %s), 0) AS movement
            FROM accounting.journal_lines l JOIN accounting.journals j
              ON j.company_id=l.company_id AND j.id=l.journal_id
            JOIN accounting.accounts a ON a.company_id=l.company_id AND a.id=l.account_id
            WHERE j.company_id=%s AND j.posted_on<=%s AND j.status='posted'
            GROUP BY a.kind,j.currency
            """,
            (dates.starts, self._id, dates.ends),
        )
        closing = dict.fromkeys(
            ("asset", "liability", "equity", "income", "expense"), 0
        )
        change = closing.copy()
        for row in rows:
            kind = row["kind"]
            if kind not in closing or row["currency"] != currency:
                raise ArithmeticError("Unexpected statement classification or currency")
            closing[kind] += int(row["closing"])
            change[kind] += int(row["movement"])
        if sum(closing.values()) or sum(change.values()):
            raise ArithmeticError("Ledger does not balance")
        # Strings preserve integer precision in web clients, including large totals.
        return {
            "company_id": str(self._id),
            "currency": currency,
            "starts": dates.starts.isoformat(),
            "ends": dates.ends.isoformat(),
            "income_minor": str(-change["income"]),
            "expenses_minor": str(change["expense"]),
            "profit_minor": str(-change["income"] - change["expense"]),
            "assets_minor": str(closing["asset"]),
            "liabilities_minor": str(-closing["liability"]),
            "equity_minor": str(-closing["equity"]),
            "unclosed_earnings_minor": str(-closing["income"] - closing["expense"]),
        }
