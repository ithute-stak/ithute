from uuid import UUID

from .statements import Statement


class Banking:
    def __init__(self, conn, company_id):
        self._conn = conn
        self._id = company_id

    def import_statement(self, statement: Statement) -> UUID:
        return self._conn.execute(
            "SELECT accounting.import_statement(%s,%s::jsonb) AS id",
            (self._id, statement.model_dump_json()),
        ).fetchone()["id"]

    def statements(self, account_id: UUID):
        return self._conn.execute(
            """SELECT * FROM accounting.bank_statements
            WHERE company_id=%s AND account_id=%s ORDER BY starts""",
            (self._id, account_id),
        ).fetchall()

    def rows(self, statement_id: UUID):
        return self._conn.execute(
            """
            SELECT r.*,m.id AS match_id,m.journal_id,m.position FROM accounting.bank_rows r
            LEFT JOIN accounting.bank_matches m ON m.company_id=r.company_id AND m.row_id=r.id
                AND m.removed_by IS NULL
            WHERE r.company_id=%s AND r.statement_id=%s ORDER BY r.booked,r.external_id
        """,
            (self._id, statement_id),
        ).fetchall()

    def match(self, row_id: UUID, journal_id: UUID, position: int) -> UUID:
        return self._conn.execute(
            "SELECT accounting.match_bank(%s,%s,%s,%s) AS id",
            (self._id, row_id, journal_id, position),
        ).fetchone()["id"]

    def unmatch(self, match_id: UUID, reason: str):
        if not reason.strip():
            raise ValueError("Give a reason for removing a match")
        self._conn.execute(
            "SELECT accounting.unmatch_bank(%s,%s,%s)", (self._id, match_id, reason)
        )

    def reconciliation(self, statement_id: UUID):
        """Return both sides as of the statement end using one consistent query."""
        row = self._conn.execute(
            """
            WITH s AS (SELECT * FROM accounting.bank_statements WHERE company_id=%s AND id=%s),
            bank AS (
                SELECT r.id,r.external_id,r.booked,r.amount_minor,m.journal_id,m.position FROM s
                JOIN accounting.bank_rows r USING(company_id,account_id)
                LEFT JOIN accounting.bank_matches m ON m.company_id=r.company_id AND m.row_id=r.id
                  AND m.removed_by IS NULL
                WHERE r.booked<=s.ends
            ), book AS (
                SELECT j.id AS journal_id,l.position,j.posted_on,j.reference,j.kind,
                    l.debit_minor-l.credit_minor AS amount_minor
                FROM s JOIN accounting.journal_lines l USING(company_id,account_id)
                JOIN accounting.journals j ON j.company_id=l.company_id AND j.id=l.journal_id
                WHERE j.status='posted' AND j.posted_on<=s.ends
            )
            SELECT s.ends,s.currency,s.closing_minor AS statement_minor,
                (SELECT coalesce(sum(amount_minor),0) FROM book) AS ledger_minor,
                (SELECT coalesce(jsonb_agg(bank ORDER BY booked,external_id),'[]')
                 FROM bank WHERE journal_id IS NULL) AS unmatched_rows,
                (SELECT coalesce(jsonb_agg(book ORDER BY posted_on,reference,position),'[]')
                 FROM book WHERE kind<>'opening' AND NOT EXISTS (
                     SELECT FROM bank WHERE bank.journal_id=book.journal_id AND bank.position=book.position
                 )) AS unmatched_lines
            FROM s
        """,
            (self._id, statement_id),
        ).fetchone()
        if not row:
            raise LookupError("Statement unavailable")
        row["ledger_minor"] = int(row["ledger_minor"])
        row["difference_minor"] = row["statement_minor"] - row["ledger_minor"]
        row["reconciled"] = not (
            row["difference_minor"] or row["unmatched_rows"] or row["unmatched_lines"]
        )
        return row
