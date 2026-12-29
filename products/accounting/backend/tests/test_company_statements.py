from datetime import date
from unittest import TestCase
from unittest.mock import Mock
from uuid import uuid4

from ithute_accounting.ledger.reports import Reports
from ithute_accounting.persistence.models import Dates


class StatementSummary(TestCase):
    def setUp(self):
        self.dates = Dates(starts=date(2027, 1, 1), ends=date(2027, 1, 31))
        self.db = Mock()
        self.company = uuid4()
        self.reports = Reports(self.db, self.company)

    def test_exact_minor_units(self):
        value = 2**55 + 3
        self.db.execute.return_value = [
            dict(kind="asset", currency="LSL", movement=value - 11, closing=value),
            dict(kind="income", currency="LSL", movement=-value, closing=-value),
            dict(kind="expense", currency="LSL", movement=11, closing=11),
            dict(kind="liability", currency="LSL", movement=0, closing=-11),
        ]
        result = self.reports.statements(self.dates, "LSL")
        self.assertEqual(result["income_minor"], str(value))
        self.assertEqual(result["assets_minor"], str(value))
        self.assertEqual(result["profit_minor"], str(value - 11))
        self.assertEqual(result["unclosed_earnings_minor"], str(value - 11))
        self.assertEqual(result["liabilities_minor"], "11")
        self.assertEqual(
            self.db.execute.call_args.args[1],
            (self.dates.starts, self.company, self.dates.ends),
        )
        self.db.execute.assert_called_once()

    def test_inconsistent_records(self):
        for change in (
            dict(kind="unknown"),
            dict(currency="USD"),
            dict(closing=1),
            dict(movement=1),
        ):
            row = dict(kind="asset", currency="LSL", closing=0, movement=0)
            row.update(change)
            self.db.execute.return_value = [row]
            with self.assertRaises(ArithmeticError):
                self.reports.statements(self.dates, "LSL")
