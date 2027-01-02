import json
from uuid import UUID, uuid4

from ..contracts.events import SourceEvent
from .models import Journal, Reversal, Rule
from .reports import Reports


class Ledger:
    """A ledger lives only for the duration of its authorized transaction."""

    def __init__(self, conn, scope):
        self._conn = conn
        self._scope = scope
        self._id = scope.company.id
        self.reports = Reports(conn, self._id)

    def _submit(self, payload: dict) -> UUID:
        return self._conn.execute(
            "SELECT accounting.submit(%s,%s::jsonb) AS id",
            (self._id, json.dumps(payload)),
        ).fetchone()["id"]

    def submit(self, entry: Journal | Reversal) -> UUID:
        return self._submit(entry.model_dump(mode="json"))

    def approve(self, journal_id: UUID):
        self._conn.execute(
            "SELECT accounting.decide(%s,%s,NULL)", (self._id, journal_id)
        )

    def reject(self, journal_id: UUID, reason: str):
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("A rejection needs a reason")
        self._conn.execute(
            "SELECT accounting.decide(%s,%s,%s)", (self._id, journal_id, reason.strip())
        )

    def journal(self, journal_id: UUID):
        row = self._conn.execute(
            "SELECT * FROM accounting.journals WHERE company_id=%s AND id=%s",
            (self._id, journal_id),
        ).fetchone()
        if not row:
            raise LookupError("Journal unavailable")
        row["lines"] = self._conn.execute(
            """SELECT account_id,debit_minor,credit_minor
            FROM accounting.journal_lines WHERE company_id=%s AND journal_id=%s ORDER BY position""",
            (self._id, journal_id),
        ).fetchall()
        return row

    def manual_reference(self, reference: str) -> UUID:
        """Resolve one tenant-local manual reference without mutation."""
        row = self._conn.execute(
            """SELECT id FROM accounting.journals
            WHERE company_id=%s AND reference=%s AND kind='manual'""",
            (self._id, reference),
        ).fetchone()
        if not row:
            raise LookupError("Journal unavailable")
        return row["id"]

    def pending(self):
        return self._conn.execute(
            """SELECT id,reference,description,submitted_by,posted_on
            FROM accounting.journals WHERE company_id=%s AND status='pending'
            ORDER BY submitted_at,id""",
            (self._id,),
        ).fetchall()

    def configure(self, rule: Rule) -> int:
        return self._conn.execute(
            """INSERT INTO accounting.posting_rules
            (company_id,source,kind,debit,credit,tax,enabled) VALUES (%s,%s,%s,%s,%s,%s,%s)
            RETURNING version""",
            (
                self._id,
                rule.source,
                rule.kind,
                rule.debit,
                rule.credit,
                rule.tax,
                rule.enabled,
            ),
        ).fetchone()["version"]

    def post_event(self, event: SourceEvent) -> UUID:
        event.key_for(self._scope)
        return self._submit(
            {
                "kind": "source",
                "reference": f"event-{uuid4()}",
                "description": f"{event.source} {event.kind} {event.source_id}",
                "currency": event.currency,
                "event": event.model_dump(mode="json"),
            }
        )
