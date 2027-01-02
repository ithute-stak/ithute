from datetime import date, datetime
from unittest import TestCase
from unittest.mock import Mock, create_autospec
from uuid import uuid4

from sqlalchemy import MetaData

from ithute_imail.business import (
    accounting,
    archive,
    contracts,
    reminders,
    reports,
    workspace,
)


class BusinessWorkspaceTests(TestCase):
    def test_legacy_renderer(self):
        from ithute_imail.business import documents

        self.assertTrue(callable(documents._render))

    def test_accounting_uses_the_callers_session_and_mailbox(self):
        ports = {key: Mock() for key in workspace.Workspace.__annotations__}
        ledger = create_autospec(contracts.Accounting, instance=True)
        ports["accounting"] = ledger
        handle = workspace.Workspace(**ports)
        db, mailbox, item, entry_id = Mock(), uuid4(), Mock(), uuid4()
        self.assertIs(
            handle.accounts_entry(item, mailbox, db), ledger.post.return_value
        )
        ledger.post.assert_called_once_with(db, mailbox, item)
        handle.accounts_report(item, mailbox, db)
        ledger.generate.assert_called_once_with(db, mailbox, item)
        handle.order_pdf(entry_id, mailbox, db)
        ledger.purchase_order.assert_called_once_with(db, mailbox, entry_id)
        self.assertEqual(ports["checkout"].mock_calls, [])

    def test_partial_receipts_and_credits_remain_distinct(self):
        ledger = accounting.MailboxAccounting(
            Mock(), Mock(), Mock(), Mock(), reports, archive
        )
        invoice = dict(
            currency="LSL",
            party="Buyer",
            reference="INV-1",
            issued="2026-12-01",
            due="2026-12-15",
            total="240.00",
            payments=[
                dict(
                    kind=kind,
                    receipt=kind,
                    recorded="2026-12-02T14:00:00+00:00",
                    amount=amount,
                )
                for kind, amount in [
                    ("payment", "100"),
                    ("credit", "30"),
                    ("reversal", "-20"),
                ]
            ],
        )
        totals = ledger.summarize([invoice], [], date(2026, 12, 1), date(2026, 12, 22))[
            "totals"
        ]["LSL"]
        self.assertEqual(totals["Profit or loss"], "210.00")
        self.assertEqual(totals["Net cash flow"], "80.00")
        self.assertEqual(totals["Receivables"], "130.00")

    def test_host_supplies_the_metadata(self):
        metadata = MetaData()
        archive.register_tables(metadata)
        accounting.register_tables(metadata)
        self.assertEqual(
            set(metadata.tables),
            {
                "imail_archive",
                "imail_series",
                "imail_receivables",
                "imail_reviews",
                "imail_activity",
                "imail_accounting",
            },
        )

    def test_reminder_window_and_settlement(self):
        ports = {key: Mock() for key in reminders.Reminders.__annotations__}
        ports["store"] = archive
        worker = reminders.Reminders(**ports)
        invoice = dict(due="2026-12-15", total="200.00", payments=[])

        def stage(day, hour):
            return worker._stage(
                invoice,
                datetime(2026, 12, day, hour, tzinfo=archive.LOCAL),
                date(2026, 12, 1),
            )

        self.assertIsNone(stage(12, 8))
        self.assertEqual(stage(12, 9), "before")
        self.assertIsNone(stage(15, 9))
        self.assertEqual(stage(16, 9), "overdue")
        invoice["payments"].append({"amount": "200.00"})
        self.assertIsNone(stage(16, 9))
