from datetime import date
from uuid import UUID

from ..persistence.models import Dates


class Payables:
    def __init__(self, conn, company_id):
        self._conn = conn
        self._id = company_id

    def statement(self, supplier_id: UUID, dates: Dates):
        rows = self._conn.execute(
            """
            SELECT id,reference,kind,issued,currency,
                CASE WHEN kind IN ('payment','credit_note') THEN gross_minor ELSE 0 END AS debit_minor,
                CASE WHEN kind IN ('bill','refund') THEN gross_minor ELSE 0 END AS credit_minor
            FROM accounting.purchases WHERE company_id=%s AND supplier_id=%s
                AND kind NOT IN ('order','expense') AND issued<=%s ORDER BY issued,sequence
            """,
            (self._id, supplier_id, dates.ends),
        ).fetchall()
        opening = balance = 0
        entries = []
        for row in rows:
            balance += row["credit_minor"] - row["debit_minor"]
            if row["issued"] < dates.starts:
                opening = balance
            else:
                entries.append(dict(**row, balance_minor=balance))
        return {"opening_minor": opening, "entries": entries, "closing_minor": balance}

    def outstanding(self, as_of: date, supplier_id: UUID | None = None):
        rows = self._conn.execute(
            """
            WITH applied AS (
                SELECT a.bill_id,sum(CASE WHEN s.kind='refund' THEN -a.amount_minor
                    ELSE a.amount_minor END) AS paid
                FROM accounting.ap_allocations a JOIN accounting.purchases s
                  ON s.company_id=a.company_id AND s.id=a.document_id
                WHERE a.company_id=%s AND s.issued<=%s GROUP BY a.bill_id
            )
            SELECT i.id,i.reference,i.supplier_id,i.issued,i.deadline,i.currency,i.gross_minor,
                (i.gross_minor-coalesce(a.paid,0))::bigint AS outstanding_minor,
                greatest(0,%s::date-i.deadline) AS overdue_days
            FROM accounting.purchases i LEFT JOIN applied a ON i.id=a.bill_id
            WHERE i.company_id=%s AND i.kind='bill' AND i.issued<=%s AND
                (%s::uuid IS NULL OR i.supplier_id=%s) AND i.gross_minor>coalesce(a.paid,0)
            ORDER BY i.deadline,i.reference
        """,
            (self._id, as_of, as_of, self._id, as_of, supplier_id, supplier_id),
        ).fetchall()
        return rows

    def ageing(self, as_of: date, supplier_id: UUID | None = None):
        totals = dict.fromkeys(("current", "1-30", "31-60", "61-90", "91+"), 0)
        for bill in self.outstanding(as_of, supplier_id):
            days = bill["overdue_days"]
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
            totals[bucket] += bill["outstanding_minor"]
        return totals
