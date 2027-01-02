from datetime import date
from uuid import UUID

from ..persistence.models import Dates


class Receivables:
    def __init__(self, conn, company_id):
        self._conn = conn
        self._id = company_id

    def statement(self, customer_id: UUID, dates: Dates):
        rows = self._conn.execute(
            """
            SELECT id,reference,kind,issued,currency,
                CASE WHEN kind IN ('invoice','refund') THEN gross_minor ELSE 0 END AS debit_minor,
                CASE WHEN kind IN ('payment','credit_note') THEN gross_minor ELSE 0 END AS credit_minor
            FROM accounting.sales WHERE company_id=%s AND customer_id=%s
                AND kind<>'quotation' AND issued<=%s ORDER BY issued,sequence
            """,
            (self._id, customer_id, dates.ends),
        ).fetchall()
        opening = balance = 0
        entries = []
        for row in rows:
            balance += row["debit_minor"] - row["credit_minor"]
            if row["issued"] < dates.starts:
                opening = balance
            else:
                entries.append(dict(**row, balance_minor=balance))
        return {"opening_minor": opening, "entries": entries, "closing_minor": balance}

    def outstanding(self, as_of: date, customer_id: UUID | None = None):
        rows = self._conn.execute(
            """
            WITH applied AS (
                SELECT a.invoice_id,sum(CASE WHEN s.kind='refund' THEN -a.amount_minor
                    ELSE a.amount_minor END) AS paid
                FROM accounting.allocations a JOIN accounting.sales s
                  ON s.company_id=a.company_id AND s.id=a.document_id
                WHERE a.company_id=%s AND s.issued<=%s GROUP BY a.invoice_id
            )
            SELECT i.id,i.reference,i.customer_id,i.issued,i.deadline,i.currency,i.gross_minor,
                (i.gross_minor-coalesce(a.paid,0))::bigint AS outstanding_minor,
                greatest(0,%s::date-i.deadline) AS overdue_days
            FROM accounting.sales i LEFT JOIN applied a ON i.id=a.invoice_id
            WHERE i.company_id=%s AND i.kind='invoice' AND i.issued<=%s AND
                (%s::uuid IS NULL OR i.customer_id=%s) AND i.gross_minor>coalesce(a.paid,0)
            ORDER BY i.deadline,i.reference
        """,
            (self._id, as_of, as_of, self._id, as_of, customer_id, customer_id),
        ).fetchall()
        return rows

    def ageing(self, as_of: date, customer_id: UUID | None = None):
        totals = dict.fromkeys(("current", "1-30", "31-60", "61-90", "91+"), 0)
        for inv in self.outstanding(as_of, customer_id):
            days = inv["overdue_days"]
            bucket = next(
                label
                for limit, label in (
                    (0, "current"),
                    (30, "1-30"),
                    (60, "31-60"),
                    (90, "61-90"),
                    (None, "91+"),
                )
                if limit is None or days <= limit
            )
            totals[bucket] += inv["outstanding_minor"]
        return totals
